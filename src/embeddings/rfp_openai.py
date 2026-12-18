from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings
from src.pipelines.rfp_settings import EMBED_MODEL


def create_embeddings():
    load_dotenv()
    return OpenAIEmbeddings(model=EMBED_MODEL)
