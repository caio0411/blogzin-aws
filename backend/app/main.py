"""FastAPI application exposing the blog API for Parte 1."""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import List

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import desc
from sqlalchemy.orm import Session

from app import schemas
from app.audit import write_audit_log
from app.aws import get_s3_client, get_sns_client
from app.config import get_settings
from app.database import Base, engine, get_db
from app.models import Post, PostStatusEnum

settings = get_settings()
app = FastAPI(title=settings.APP_NAME)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.on_event("startup")
def on_startup():
    Base.metadata.create_all(bind=engine)


@app.get("/posts", response_model=schemas.PostListResponse)
def list_posts(db: Session = Depends(get_db)):
    posts: List[Post] = db.query(Post).order_by(desc(Post.created_at)).all()
    payload = [
        schemas.PostBase(
            id=str(post.id),
            author_name=post.author_name,
            caption=post.caption,
            status=post.status,
            public_url=post.public_url,
            created_at=post.created_at or datetime.now(timezone.utc),
        )
        for post in posts
    ]
    return schemas.PostListResponse(posts=payload)


@app.post("/posts", response_model=schemas.PostCreateResponse, status_code=201)
def create_post(
    caption: str = Form(...),
    author: str = Form("Visitante"),
    image: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    if image.content_type not in {"image/jpeg", "image/png"}:
        raise HTTPException(status_code=400, detail="Only JPEG or PNG files are allowed")

    s3_client = get_s3_client()
    sns_client = get_sns_client()

    object_key = f"uploads/{uuid.uuid4()}_{image.filename}"
    image.file.seek(0)
    s3_client.upload_fileobj(image.file, settings.S3_UNPROCESSED_BUCKET, object_key)

    author_name = author.strip() or "Visitante"

    post = Post(
        author_name=author_name,
        caption=caption,
        original_object_key=object_key,
        status=PostStatusEnum.PENDING,
    )
    db.add(post)
    db.commit()
    db.refresh(post)

    message = json.dumps(
        {
            "post_id": str(post.id),
            "bucket": settings.S3_UNPROCESSED_BUCKET,
            "object_key": object_key,
            "content_type": image.content_type,
        }
    )
    sns_client.publish(TopicArn=settings.SNS_IMAGE_TOPIC_ARN, Message=message)

    write_audit_log(
        action="CREATE_POST",
        actor=author_name,
        details={"post_id": str(post.id), "caption": caption},
    )

    return schemas.PostCreateResponse(
        post_id=str(post.id),
        status=post.status,
        message="Upload received and queued for processing",
    )


@app.put("/posts/{post_id}", response_model=schemas.PostBase)
def update_post(
    post_id: str,
    caption: str = Form(...),
    author: str = Form("Visitante"),
    image: UploadFile | None = File(None),
    db: Session = Depends(get_db),
):
    post: Post | None = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    new_caption = caption.strip()
    if not new_caption:
        raise HTTPException(status_code=400, detail="Caption cannot be empty")

    s3_client = get_s3_client()
    sns_client = get_sns_client()

    post.author_name = author.strip() or post.author_name
    post.caption = new_caption

    image_replaced = False
    if image:
        if image.content_type not in {"image/jpeg", "image/png"}:
            raise HTTPException(status_code=400, detail="Only JPEG or PNG files are allowed")

        new_key = f"uploads/{uuid.uuid4()}_{image.filename}"
        image.file.seek(0)
        s3_client.upload_fileobj(image.file, settings.S3_UNPROCESSED_BUCKET, new_key)

        # Remove old objects
        for bucket, key in [
            (settings.S3_UNPROCESSED_BUCKET, post.original_object_key),
            (settings.S3_PROCESSED_BUCKET, post.processed_object_key),
        ]:
            if key:
                try:
                    s3_client.delete_object(Bucket=bucket, Key=key)
                except Exception:
                    pass

        post.original_object_key = new_key
        post.processed_object_key = None
        post.public_url = None
        post.status = PostStatusEnum.PENDING
        image_replaced = True

        message = json.dumps(
            {
                "post_id": str(post.id),
                "bucket": settings.S3_UNPROCESSED_BUCKET,
                "object_key": new_key,
                "content_type": image.content_type,
            }
        )
        sns_client.publish(TopicArn=settings.SNS_IMAGE_TOPIC_ARN, Message=message)

    db.commit()
    db.refresh(post)

    write_audit_log(
        action="UPDATE_POST_IMAGE" if image_replaced else "UPDATE_POST_DETAILS",
        actor=post.author_name,
        details={"post_id": str(post.id)},
    )

    return schemas.PostBase(
        id=str(post.id),
        author_name=post.author_name,
        caption=post.caption,
        status=post.status,
        public_url=post.public_url,
        created_at=post.created_at or datetime.now(timezone.utc),
    )


@app.delete("/posts/{post_id}", status_code=204)
def delete_post(post_id: str, db: Session = Depends(get_db)):
    post: Post | None = db.query(Post).filter(Post.id == post_id).first()
    if not post:
        raise HTTPException(status_code=404, detail="Post not found")

    s3_client = get_s3_client()
    for bucket, key in [
        (settings.S3_UNPROCESSED_BUCKET, post.original_object_key),
        (settings.S3_PROCESSED_BUCKET, post.processed_object_key),
    ]:
        if key:
            try:
                s3_client.delete_object(Bucket=bucket, Key=key)
            except Exception:
                pass

    db.delete(post)
    db.commit()

    write_audit_log(
        action="DELETE_POST",
        actor=post.author_name,
        details={"post_id": str(post.id)},
    )

    return


@app.get("/health")
def healthcheck():
    return {"status": "ok"}
