
const API_BASE_URL = 'http://localhost:8000'

export async function uploadDocument(file, category) {
  const formData = new FormData()

  formData.append('file', file)
  formData.append('doc_category', category)

  const response = await fetch(`${API_BASE_URL}/upload`, {
    method: 'POST',
    body: formData,
  })

  const data = await response.json()

  if (!response.ok || data.error) {
    throw new Error(data.detail || data.error || 'Document upload failed.')
  }

  return data
}

export async function queryDocuments(question, docCategory = null) {
  const response = await fetch(`${API_BASE_URL}/query`, {
    method: 'POST',
    headers: {
      'Content-Type': 'application/json',
    },
    body: JSON.stringify({
      question,
      doc_category: docCategory || null,
    }),
  })

  const data = await response.json()

  if (!response.ok) {
    throw new Error(
      data.detail || data.error || 'Unable to process your question.'
    )
  }

  return data
}
