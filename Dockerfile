FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

# 기본은 CE 리랭킹([reranking]) 없이 쓰는 가벼운 이미지다. torch까지 넣을 때만 compose.gpu.yaml이 requirements-reranking.txt로 바꾼다.
ARG REQUIREMENTS=requirements.txt
COPY requirements.txt requirements-reranking.txt ./
RUN pip install --no-cache-dir -r ${REQUIREMENTS}

RUN useradd --create-home app
COPY --chown=app:app src ./src
COPY --chown=app:app configs ./configs
USER app

EXPOSE 8080
# 답변 중인 대화를 메모리에 기록하므로 worker는 1개로 고정한다. (docs/ARCHITECTURE.md 8장)
CMD ["uvicorn", "src.main:app", "--host", "0.0.0.0", "--port", "8080", "--workers", "1"]
