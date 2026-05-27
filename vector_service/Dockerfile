FROM python:3.12-slim
WORKDIR /app
COPY ./vector_service/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY ./vector_service /app
COPY ./common /app/common
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8001"]
