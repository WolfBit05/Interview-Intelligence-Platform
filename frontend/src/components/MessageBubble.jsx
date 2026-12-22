import ReactMarkdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import SourceList from './SourceList'

function MessageBubble({ message }) {
  const isAssistant = message.role === 'assistant'

  return (
    <article className={`message-row ${message.role}`}>

      {isAssistant && (
        <div className="message-avatar">✦</div>
      )}

      <div className="message-content">

        <div className="message-author">
          {isAssistant ? 'AI Assistant' : 'You'}
        </div>

        <div className="message-body">
          {isAssistant ? (
            <ReactMarkdown remarkPlugins={[remarkGfm]}>
                {message.content}
            </ReactMarkdown>
          ) : (
            <p>{message.content}</p>
          )}
        </div>

        {message.status === 'loading' && (
          <div className="typing-indicator">
            <span />
            <span />
            <span />
          </div>
        )}

        {message.error && (
          <p className="message-error">{message.error}</p>
        )}

        {isAssistant && !message.status && (
          <SourceList matches={message.matches || []} />
        )}

      </div>

    </article>
  )
}

export default MessageBubble
