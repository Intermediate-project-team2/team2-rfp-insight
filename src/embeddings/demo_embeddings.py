"""API 키 없이 LangChain 검색 흐름을 확인하는 문자 기반 테스트용 임베딩."""
from hashlib import blake2b
from langchain_core.embeddings import Embeddings


class DemoEmbeddings(Embeddings):
    def embed_query(self, text):
        text = "".join(text.lower().split())
        vector = [0.0] * 2048
        for width in (1, 2):
            for i in range(len(text) - width + 1):
                token = text[i:i + width].encode()
                index = int.from_bytes(blake2b(token, digest_size=2).digest(), "big")
                vector[index % len(vector)] += width
        return vector

    def embed_documents(self, texts):
        return [self.embed_query(text) for text in texts]
