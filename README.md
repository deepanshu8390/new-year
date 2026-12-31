# New Year 2027

A Hinglish New Year greeting: an animated film, a chakra game, a matki with predictions, a letter with a PDF, and an admin screen. FastAPI and MongoDB.

## Run locally

```
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
cp .env.example .env    # fill in MongoDB and the admin password
./run.sh
```

Page: http://localhost:2027. Admin: http://localhost:2027/admin

## Render

New Web Service, build command `pip install -r requirements.txt`, start command:

```
uvicorn app:app --host 0.0.0.0 --port $PORT
```

Set the variables from `.env.example` under Environment. In MongoDB Atlas, Network Access must allow Render.

## Credits

The voice was made with the Piper text-to-speech model hi_IN "pratham". Its training data is licensed CC BY-NC-SA, so this page is for non-commercial use.
