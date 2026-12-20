from dotenv import load_dotenv
from langchain_openai import OpenAIEmbeddings


def create_embeddings(model: str):
    load_dotenv()
    return OpenAIEmbeddings(model=model)
