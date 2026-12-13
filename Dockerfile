FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV MARKETLAB_HOST=0.0.0.0
# first start: download the history and run the backtest (10-20 min), then serve
CMD ["sh", "-c", "[ -f data/swing_summary.json ] || python -m lab.setup; exec python -u app.py"]
