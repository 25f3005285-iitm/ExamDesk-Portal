import os

from dotenv import load_dotenv

from app import create_app
from config import Config, ProductionConfig

load_dotenv()
app = create_app(ProductionConfig if os.getenv("APP_ENV", "").lower() == "production" else Config)


if __name__ == "__main__":
    app.run(
        host=os.getenv("HOST", "127.0.0.1"),
        port=int(os.getenv("PORT", "5000")),
        debug=app.config["DEBUG"],
    )
