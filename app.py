import os
from dotenv import load_dotenv
from flask import Flask, render_template

from faysal.admin import admin_bp
from faysal.incidents import incidents_bp
from faysal.organizer import organizer_bp
from faysal.shifts import shifts_bp
from faysal.teams import teams_bp
from faysal.venues import venues_bp
from nidhi.queries.auth_db import auth_bp
from shah.award import awards_bp
from shah.budget import budget_bp
from shah.judging import judging_bp
from shah.languages import languages_bp
from shah.projects import projects_bp
from nidhi.api import nidhi_bp

load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")

for bp in (#bleprint set hocche
    auth_bp,
    teams_bp,
    projects_bp,
    languages_bp,
    organizer_bp,
    venues_bp,
    shifts_bp,
    incidents_bp,
    admin_bp,
    awards_bp,
    budget_bp,
    judging_bp,
    nidhi_bp,
):
    app.register_blueprint(bp)


@app.route("/")#main login page e niye jacche, index html 311
def portal():
    return render_template("index.html")


if __name__ == "__main__":
    app.run(debug=True)