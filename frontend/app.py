import streamlit as st
import requests
import os

API_URL = os.getenv("API_URL", "http://localhost:8000")

# ── Page config ───────────────────────────────────────────────────────────────
st.set_page_config(
    page_title="Adaptive RAG Chatbot",
    page_icon="🤖",
    layout="centered",
)

st.title("🤖 Adaptive RAG Chatbot")
st.caption("Powered by LangGraph · Gemini · ChromaDB")

# ── Session state ─────────────────────────────────────────────────────────────
if "messages" not in st.session_state:
    st.session_state.messages = []

# ── Sidebar ───────────────────────────────────────────────────────────────────
with st.sidebar:
    st.header("About")
    st.markdown("""
This chatbot uses **Adaptive RAG**:
1. Routes your question to a local knowledge base or web search
2. Grades retrieved documents for relevance
3. Checks generated answers for hallucinations
4. Retries automatically up to 3 times
    """)

    st.divider()

    # Health check
    if st.button("Check API health"):
        try:
            r = requests.get(f"{API_URL}/health", timeout=5)
            if r.status_code == 200:
                st.success("API is online ✅")
            else:
                st.error(f"API returned {r.status_code}")
        except Exception as e:
            st.error(f"Cannot reach API: {e}")

    st.divider()

    if st.button("Clear chat"):
        st.session_state.messages = []
        st.rerun()

# ── Chat history ──────────────────────────────────────────────────────────────
for msg in st.session_state.messages:
    with st.chat_message(msg["role"]):
        st.markdown(msg["content"])
        if msg.get("sources"):
            with st.expander("Sources"):
                for s in msg["sources"]:
                    st.markdown(f"- {s}")
        if msg.get("retries") is not None:
            st.caption(f"Generation retries: {msg['retries']}")

# ── Input ─────────────────────────────────────────────────────────────────────
if question := st.chat_input("Ask anything..."):

    # Show user message
    st.session_state.messages.append({"role": "user", "content": question})
    with st.chat_message("user"):
        st.markdown(question)

    # Call API
    with st.chat_message("assistant"):
        with st.spinner("Thinking..."):
            try:
                response = requests.post(
                    f"{API_URL}/ask",
                    json={"question": question},
                    timeout=60,
                )
                response.raise_for_status()
                data = response.json()

                answer  = data["answer"]
                sources = data.get("sources", [])
                retries = data.get("retries", 0)

                st.markdown(answer)

                if sources:
                    with st.expander("Sources"):
                        for s in sources:
                            st.markdown(f"- {s}")

                st.caption(f"Generation retries: {retries}")

                st.session_state.messages.append({
                    "role":    "assistant",
                    "content": answer,
                    "sources": sources,
                    "retries": retries,
                })

            except requests.exceptions.ConnectionError:
                st.error("Cannot connect to the API. Is the backend running?")
            except requests.exceptions.Timeout:
                st.error("Request timed out. The backend may be overloaded.")
            except requests.exceptions.HTTPError as e:
                st.error(f"API error: {e.response.json().get('detail', str(e))}")
            except Exception as e:
                st.error(f"Unexpected error: {e}")
