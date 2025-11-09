import type { FormEvent } from 'react'
import { useEffect, useRef, useState } from 'react'

type Post = {
  id: string
  author_name: string
  caption: string
  status: string
  public_url?: string | null
  created_at: string
}

const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

export default function App() {
  const [author, setAuthor] = useState('')
  const [caption, setCaption] = useState('')
  const [imageFile, setImageFile] = useState<File | null>(null)
  const [posts, setPosts] = useState<Post[]>([])
  const [loadingPosts, setLoadingPosts] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [editingId, setEditingId] = useState<string | null>(null)
  const fileInputRef = useRef<HTMLInputElement | null>(null)

  const fetchPosts = async () => {
    try {
      setLoadingPosts(true)
      const res = await fetch(`${API_BASE}/posts`)
      if (!res.ok) throw new Error('Não foi possível listar os posts')
      const data = await res.json()
      setPosts(data.posts ?? [])
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Erro ao carregar posts')
    } finally {
      setLoadingPosts(false)
    }
  }

  useEffect(() => {
    fetchPosts()
  }, [])

  const resetForm = () => {
    setCaption('')
    setAuthor('')
    setImageFile(null)
    setEditingId(null)
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
  }

  const handleUpload = async (event: FormEvent) => {
    event.preventDefault()
    const trimmedCaption = caption.trim()
    if (!trimmedCaption) {
      setMessage('Descreva a foto antes de enviar ou atualizar.')
      return
    }

    if (!editingId && !imageFile) {
      setMessage('Selecione uma imagem antes de enviar.')
      return
    }

    try {
      setBusy(true)
      setMessage(editingId ? 'Atualizando post...' : 'Enviando postagem...')

      const formData = new FormData()
      formData.append('author', author || 'Visitante')
      formData.append('caption', trimmedCaption)
      if (imageFile) {
        formData.append('image', imageFile)
      }

      const url = editingId ? `${API_BASE}/posts/${editingId}` : `${API_BASE}/posts`
      const method = editingId ? 'PUT' : 'POST'

      const res = await fetch(url, {
        method,
        body: formData,
      })

      if (!res.ok) {
        throw new Error((await res.json()).detail ?? 'Erro ao salvar post')
      }

      resetForm()
      setMessage(editingId ? 'Post atualizado! Aguarde o reprocessamento.' : 'Post enviado! Aguarde o processamento.')
      fetchPosts()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Falha ao salvar o post')
    } finally {
      setBusy(false)
    }
  }

  const startEditing = (post: Post) => {
    setEditingId(post.id)
    setAuthor(post.author_name === 'Visitante' ? '' : post.author_name)
    setCaption(post.caption)
    setMessage('Editando post selecionado.')
    if (fileInputRef.current) {
      fileInputRef.current.value = ''
    }
    setImageFile(null)
  }

  const handleDelete = async (postId: string) => {
    const confirmed = window.confirm('Tem certeza que deseja excluir este post?')
    if (!confirmed) return
    try {
      setBusy(true)
      setMessage('Excluindo post...')
      const res = await fetch(`${API_BASE}/posts/${postId}`, { method: 'DELETE' })
      if (!res.ok) {
        throw new Error((await res.json()).detail ?? 'Erro ao excluir post')
      }
      if (editingId === postId) {
        resetForm()
      }
      setMessage('Post excluído.')
      fetchPosts()
    } catch (err) {
      setMessage(err instanceof Error ? err.message : 'Falha ao excluir o post')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="page">
      <header>
        <h1>Blogzin</h1>
        <span className="subtitle">O blog vale-tudo</span>
      </header>

      <section className="card">
        <h2>{editingId ? 'Editar Postagem' : 'Nova Postagem'}</h2>
        <form onSubmit={handleUpload} className="post-form">
          <label>
            Autor (opcional)
            <input
              value={author}
              onChange={(e) => setAuthor(e.target.value)}
              placeholder="Visitante"
              disabled={busy && Boolean(editingId)}
            />
          </label>
          <label>
            Legenda
            <textarea
              value={caption}
              onChange={(e) => setCaption(e.target.value)}
              placeholder="Descreva a foto"
            />
          </label>
          <label className="file-picker">
            {editingId ? 'Trocar imagem (opcional)' : 'Imagem (PNG/JPEG)'}
            <input
              type="file"
              accept="image/png,image/jpeg"
              ref={fileInputRef}
              onChange={(e) => setImageFile(e.target.files?.[0] ?? null)}
            />
          </label>
          <div className="actions">
            <button type="submit" disabled={busy}>
              {editingId ? 'Salvar alterações' : 'Enviar para processamento'}
            </button>
            {editingId && (
              <button type="button" className="ghost" onClick={resetForm} disabled={busy}>
                Cancelar edição
              </button>
            )}
          </div>
        </form>
      </section>

      {message && <div className="banner">{message}</div>}

      <section className="card">
        <div className="section-head">
          <h2>Posts ({posts.length})</h2>
          <button type="button" className="ghost" onClick={fetchPosts} disabled={loadingPosts}>
            {loadingPosts ? 'Atualizando...' : 'Atualizar'}
          </button>
        </div>
        {loadingPosts ? (
          <p>Carregando...</p>
        ) : posts.length === 0 ? (
          <p>Nenhum post ainda.</p>
        ) : (
          <div className="post-grid">
            {posts.map((post) => (
              <article key={post.id}>
                <header>
                  <span>{new Date(post.created_at).toLocaleString()}</span>
                  <strong className={`status status-${post.status.toLowerCase()}`}>{post.status}</strong>
                </header>
                <small className="author">por {post.author_name}</small>
                <p>{post.caption}</p>
                {post.public_url && <img src={post.public_url} alt={post.caption} />}
                <div className="card-actions">
                  <button type="button" onClick={() => startEditing(post)} disabled={busy}>
                    Editar
                  </button>
                  <button type="button" className="danger" onClick={() => handleDelete(post.id)} disabled={busy}>
                    Excluir
                  </button>
                </div>
              </article>
            ))}
          </div>
        )}
      </section>
    </div>
  )
}
