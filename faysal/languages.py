import pymysql
from flask import Blueprint, request, jsonify, session
from db import get_db

languages_bp = Blueprint("languages", __name__)


def _user_owns_project(cur, user_id, project_id):
    cur.execute(
        """
        SELECT p.project_id
        FROM `Project` p
        JOIN `Participant` pt ON p.team_id = pt.team_id
        WHERE p.project_id = %s AND pt.user_id = %s
        """,
        (project_id, user_id),
    )
    return cur.fetchone() is not None


@languages_bp.route("/api/projects/<int:project_id>/languages", methods=["GET"])
def get_project_languages(project_id):
    conn = get_db()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT project_id FROM `Project` WHERE project_id = %s",
                (project_id,),
            )
            if not cur.fetchone():
                return jsonify({"error": "Project not found"}), 404

            cur.execute(
                """
                SELECT programming_language
                FROM `Project_Language`
                WHERE project_id = %s
                ORDER BY programming_language ASC
                """,
                (project_id,),
            )
            rows = cur.fetchall()
        return jsonify([r["programming_language"] for r in rows]), 200
    finally:
        conn.close()


@languages_bp.route("/api/projects/<int:project_id>/languages", methods=["POST"])
def add_project_language(project_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    language = str(data.get("programming_language", "")).strip()
    if not language or len(language) > 50:
        return jsonify({"error": "programming_language is required (max 50 chars)"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _user_owns_project(cur, session["user_id"], project_id):
                return jsonify({"error": "Only members of this project's team can add languages"}), 403

            cur.execute(
                "INSERT INTO `Project_Language` (project_id, programming_language) VALUES (%s, %s)",
                (project_id, language),
            )
        conn.commit()
        return jsonify({
            "message": "Language added",
            "project_id": project_id,
            "programming_language": language,
        }), 201
    except pymysql.err.IntegrityError:
        conn.rollback()
        return jsonify({"error": "Language already added to this project"}), 409
    finally:
        conn.close()


@languages_bp.route("/api/projects/<int:project_id>/languages", methods=["DELETE"])
def remove_project_language(project_id):
    if "user_id" not in session:
        return jsonify({"error": "Login required"}), 401

    data = request.get_json() or {}
    language = str(data.get("programming_language", "")).strip()
    if not language:
        return jsonify({"error": "programming_language is required"}), 400

    conn = get_db()
    try:
        with conn.cursor() as cur:
            if not _user_owns_project(cur, session["user_id"], project_id):
                return jsonify({"error": "Only members of this project's team can remove languages"}), 403

            cur.execute(
                "DELETE FROM `Project_Language` WHERE project_id = %s AND programming_language = %s",
                (project_id, language),
            )
            if cur.rowcount == 0:
                return jsonify({"error": "Language not found on this project"}), 404
        conn.commit()
        return jsonify({"message": "Language removed"}), 200
    finally:
        conn.close()