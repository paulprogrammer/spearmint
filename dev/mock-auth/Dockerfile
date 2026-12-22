FROM docker.io/library/python:3.13-alpine
RUN apk add --no-cache openssl
WORKDIR /app
COPY dev/mock-auth/server.py /app/server.py
EXPOSE 9000
CMD ["python3", "/app/server.py"]
