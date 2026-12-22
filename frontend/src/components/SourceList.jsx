
import '../styles/source-list.css'

function SourceList({ matches = [] }) {
  if (!matches.length) {
    return null
  }

  return (
    <section className="sources-section">
      <div className="sources-heading">
        <span>⌕</span>
        <strong>Supporting evidence</strong>
        <span className="source-count">{matches.length}</span>
      </div>

      {matches.map((match, index) => (
        <details
          className="source-item"
          key={`${match.filename}-${match.chunk_id}-${index}`}
        >
          <summary>
            <span className="source-filename">
              {match.filename}
            </span>

            <span className="source-meta">
              {match.doc_category} · Chunk {match.chunk_id}
            </span>

            <span className="source-score">
                Score: {Number(match.score).toFixed(3)}
            </span>
          </summary>

          <p>{match.text}</p>
        </details>
      ))}
    </section>
  )
}

export default SourceList
