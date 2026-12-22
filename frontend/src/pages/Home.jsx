
import { useEffect, useRef, useState } from 'react'

import UploadForm from '../components/UploadForm'
import MessageList from '../components/MessageList'
import ChatComposer from '../components/ChatComposer'

import { queryDocuments } from '../services/api'

import '../styles/home.css'
import '../styles/chat.css'

function Home({ theme, onToggleTheme }) {
  const [messages, setMessages] = useState([])
  const [category, setCategory] = useState('')
  const [showUploads, setShowUploads] = useState(false)
  const [isLoading, setIsLoading] = useState(false)

  const messagesEndRef = useRef(null)

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({
      behavior: 'smooth',
    })
  }, [messages])

  const handleSend = async (question) => {
    if (isLoading) return

    const userMessage = {
      id: crypto.randomUUID(),
      role: 'user',
      content: question,
    }

    const assistantId = crypto.randomUUID()

    const loadingMessage = {
      id: assistantId,
      role: 'assistant',
      content: '',
      status: 'loading',
    }

    setMessages((previous) => [
      ...previous,
      userMessage,
      loadingMessage,
    ])

    setIsLoading(true)

    try {
      const result = await queryDocuments(
        question,
        category || null
      )

      setMessages((previous) =>
        previous.map((message) =>
          message.id === assistantId
            ? {
                ...message,
                content: result.answer,
                matches: result.matches || [],
                status: null,
              }
            : message
        )
      )

    } catch (error) {
      setMessages((previous) =>
        previous.map((message) =>
          message.id === assistantId
            ? {
                ...message,
                content: 'I could not process your question.',
                status: null,
                error: error.message,
              }
            : message
        )
      )
    } finally {
      setIsLoading(false)
    }
  }

  const startNewChat = () => {
    if (isLoading) return

    setMessages([])
    setCategory('')
    setShowUploads(false)
  }

  const handleSuggestion = (question) => {
    handleSend(question)
  }

  return (
    <div className="app-layout">

      <aside className="sidebar">

        <div className="sidebar-brand">
          <div className="brand-icon">✦</div>
          <span>Interview Intelligence</span>
        </div>

        <button
          className="new-chat-button"
          onClick={startNewChat}
          disabled={isLoading}
        >
          <span>＋</span> New Chat
        </button>

        <div className="sidebar-section">
          <span className="sidebar-label">WORKSPACE</span>

          <div className="sidebar-item active">
            <span>▤</span> Documents
          </div>
        </div>

        <div className="sidebar-bottom">
          <div className="sidebar-item">
            <span>⚙</span> Settings
          </div>
        </div>

      </aside>

      <main className="chat-workspace">

        <header className="topbar">

          <div className="mobile-brand">
            Interview Intelligence
          </div>

          <div className="topbar-right">
            <button
              className="theme-toggle"
              onClick={onToggleTheme}
              aria-label="Toggle theme"
            >
              {theme === 'light' ? '☾' : '☀'}
            </button>
          </div>

        </header>

        <div className="conversation-area">

          {messages.length === 0 ? (

            <section className="welcome-section">

              <div className="welcome-icon">✦</div>

              <h1>Your documents, understood.</h1>

              <p>
                Ask questions, explore insights and discover
                information across your documents.
              </p>

              <div className="suggestion-grid">

                <button
                  className="suggestion-card"
                  onClick={() => handleSuggestion(
                    'What are my technical skills and professional experience?'
                  )}
                >
                  <span>⌕</span>
                  <h3>Explore your resume</h3>
                  <p>Discover your skills and experience.</p>
                </button>

                <button
                  className="suggestion-card"
                  onClick={() => handleSuggestion(
                    'What technical skills and qualifications does the job description require?'
                  )}
                >
                  <span>▤</span>
                  <h3>Analyse job descriptions</h3>
                  <p>Understand requirements and expectations.</p>
                </button>

                <button
                  className="suggestion-card"
                  onClick={() => handleSuggestion(
                    'Compare my resume with the job description and identify matching skills and gaps.'
                  )}
                >
                  <span>✧</span>
                  <h3>Find relevant evidence</h3>
                  <p>Retrieve supporting information from documents.</p>
                </button>

              </div>

            </section>

          ) : (

            <MessageList
              messages={messages}
              messagesEndRef={messagesEndRef}
            />

          )}

        </div>

        <div className="composer-dock">

          {showUploads && (
            <div className="attachment-panel">
              <UploadForm
                onUploadComplete={() => {
                  // Documents are now indexed and available for retrieval.
                }}
              />
            </div>
          )}

          <ChatComposer
            onSend={handleSend}
            disabled={isLoading}
            category={category}
            onCategoryChange={setCategory}
            onAttach={() => setShowUploads((previous) => !previous)}
          />

        </div>

        <footer className="workspace-footer">
          Interview Intelligence Platform · Evidence-grounded AI
        </footer>

      </main>

    </div>
  )
}

export default Home
