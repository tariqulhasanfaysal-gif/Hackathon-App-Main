import os
from flask import Flask, render_template, redirect, url_for, session

# Your blueprints
from auth import auth_bp
from teams import teams_bp
from projects import projects_bp
from organizer import organizer_bp

# Teammate 2's blueprints (adjust filenames if saved differently)
from awards import awards_bp
from budget import budget_bp
from judging import judging_bp

# Nidhi's feature controllers (skip auth_controller to keep your login/signup)
from controllers import (
    borrows_controller,
    events_controller,
    home_controller,
    inventory_controller,
)
from controllers.common import get_csrf_token

app = Flask(__name__)
app.secret_key = os.getenv("SECRET_KEY", "dev-secret-key")

# Register all blueprints
app.register_blueprint(auth_bp)
app.register_blueprint(teams_bp)
app.register_blueprint(projects_bp)
app.register_blueprint(organizer_bp)
app.register_blueprint(awards_bp)
app.register_blueprint(budget_bp)
app.register_blueprint(judging_bp)

# Register Nidhi's non-auth controllers
home_controller.register_routes(app)
events_controller.register_routes(app)
inventory_controller.register_routes(app)
borrows_controller.register_routes(app)


# Inject CSRF token for Nidhi's Jinja forms
# (If her templates call {{ csrf_token() }} with parentheses, return get_csrf_token without calling it)
@app.context_processor
def inject_csrf():
    return {"csrf_token": get_csrf_token()}


# Keep /, /login, and /logout directly on app so Nidhi's url_for("login") / url_for("logout") resolve cleanly
@app.route("/")
def portal():
    return render_template("index.html")


@app.route("/login", methods=["GET"])
def login():
    return redirect(url_for("portal"))


@app.route("/logout", methods=["GET"])
def logout():
    session.clear()
    return redirect(url_for("portal"))


if __name__ == "__main__":
    app.run(debug=True)