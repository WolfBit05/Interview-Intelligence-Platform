import { useState } from "react";
import ReactMarkdown from "react-markdown";

function QueryForm() {
    const [question, setQuestion] = useState("");
    const [queryStatus, setQueryStatus] = useState("");
    const [answer, setAnswer] = useState("");
    const [matches, setMatches] = useState([]);

    const handleSubmit = async (event) => {
    event.preventDefault();

    if (!question.trim()) {
        setQueryStatus("error");
        setAnswer("Please enter a question.");
        return;
    }

    setQueryStatus("asking");
    setAnswer("");
    setMatches([]);

    try {
        const response = await fetch("http://localhost:8000/query", {
            method: "POST",
            headers: {
                "Content-Type": "application/json",
            },
            body: JSON.stringify({
                question: question,
            }),
        });

        const data = await response.json();

        if (response.ok) {
            setQueryStatus("success");
            setAnswer(data.answer);
            setMatches(data.matches);
        } else {
            setQueryStatus("error");
            setAnswer(data.error || "Query failed.");
        }

        } catch {
            setQueryStatus("error");
            setAnswer(
                "Unable to reach the server. Please make sure the backend is running."
            );
        }
};

    return (
        <>
        <form onSubmit={handleSubmit}>
            <textarea
                value={question}
                onChange={(event) => {
                    setQuestion(event.target.value);
                }}
                placeholder="Ask about your uploaded documents..."
            />

            <button
                type="submit"
                disabled={queryStatus === "asking"}
            >
                {queryStatus === "asking" ? "Asking..." : "Ask"}
            </button>
        </form>

        {answer && (
            <div>
                <h3>Answer</h3>
                <ReactMarkdown>{answer}</ReactMarkdown>
            </div>
        )}

        {matches.length > 0 && (
            <div className="sources-section">
                <h3>Sources ({matches.length})</h3>

                {matches.map((match) => (
                    <details key={match.chunk_id}
                    className="source-item"
                    >
                        <summary>
                            {match.filename} · Chunk {match.chunk_id} · {match.doc_category} · Score: {match.score.toFixed(2)}
                        </summary>

                        <p>
                            {match.text}
                        </p>
                    </details>
                ))}
            </div>
        )}
        </>
    );
}

export default QueryForm;