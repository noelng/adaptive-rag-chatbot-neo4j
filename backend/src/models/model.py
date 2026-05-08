from dotenv import load_dotenv
from langchain_google_genai import ChatGoogleGenerativeAI
from langchain_huggingface import HuggingFaceEmbeddings

load_dotenv()

# LLM — Google Gemini (free tier, API calls only at query time)
llm_model = ChatGoogleGenerativeAI(
    model="gemini-2.0-flash",
    temperature=0
)

# Embeddings — local HuggingFace model, no API calls, no quota limits
embed_model = HuggingFaceEmbeddings(model_name="all-MiniLM-L6-v2")