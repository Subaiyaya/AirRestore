FROM python:3.11-slim
RUN useradd -m -u 1000 app
WORKDIR /app
COPY pyproject.toml README.md LICENSE NOTICE.md ./
COPY airrestore/ ./airrestore/
RUN pip install --no-cache-dir "torch>=2.6" --index-url https://download.pytorch.org/whl/cpu && pip install --no-cache-dir .
COPY space/app.py /app/space/app.py
USER app
ENV HOME=/home/app OMP_NUM_THREADS=4
EXPOSE 7860
CMD ["python", "space/app.py"]
