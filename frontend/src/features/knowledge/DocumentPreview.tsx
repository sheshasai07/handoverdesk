import { useEffect, useRef, useState } from 'react'
import type { ApiClient, KnowledgeDocument } from '../../api/client'
import { Notice } from '../../components/Shared'

export function DocumentPreview({ client, documentId, attachment }: {
  client: ApiClient; documentId: number; attachment: NonNullable<KnowledgeDocument['attachment']>
}) {
  const container = useRef<HTMLDivElement>(null)
  const [url, setUrl] = useState('')
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const isDocx = attachment.filename.toLowerCase().endsWith('.docx')
  const isPdf = attachment.content_type === 'application/pdf'

  useEffect(() => {
    let active = true
    let objectUrl = ''
    const host = container.current
    const target = document.createElement('div')
    host?.replaceChildren(target)
    setUrl(''); setError(''); setLoading(true)
    async function load() {
      try {
        const file = await client.downloadKnowledgeFile(documentId)
        if (!active) return
        if (isDocx) {
          const { renderAsync } = await import('docx-preview')
          if (!active) return
          await renderAsync(await file.arrayBuffer(), target, undefined, {
            className: 'kb-document', inWrapper: true, ignoreWidth: true,
            useBase64URL: true, renderAltChunks: false,
          })
        } else {
          objectUrl = URL.createObjectURL(file)
          setUrl(objectUrl)
        }
      } catch (cause) {
        if (active) setError(cause instanceof Error ? cause.message : 'Could not preview this document. Use Download original document.')
      } finally { if (active) setLoading(false) }
    }
    void load()
    return () => {
      active = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
      host?.replaceChildren()
    }
  }, [client, documentId, isDocx])

  return <section className="original-document-preview" aria-label="Original document preview">
    <h3>Document preview</h3>
    {loading && <p className="list-loading" role="status">Loading original document…</p>}
    {error && <Notice message={error} />}
    {isDocx ? <div className="word-document-preview" ref={container} hidden={Boolean(error)} /> : url && (isPdf
      ? <iframe className="original-file-frame" src={url} title={`Preview of ${attachment.filename}`} referrerPolicy="no-referrer" />
      : <iframe className="original-file-frame" src={url} title={`Preview of ${attachment.filename}`} sandbox="" referrerPolicy="no-referrer" />)}
  </section>
}
