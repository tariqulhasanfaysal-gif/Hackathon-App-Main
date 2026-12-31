from datetime import datetime
from decimal import Decimal
from flask import Blueprint, jsonify, request, session
from nidhi import queries as nq

nidhi_bp = Blueprint("nidhi", __name__)

ORG_ACTIONS = {
    "session_create", "session_update", "session_delete",
    "item_create", "item_update", "item_delete",
    "borrow_approve", "borrow_reject", "borrow_checkin",
}
PART_ACTIONS = {"session_attend", "session_leave", "borrow_request", "borrow_cancel"}


def _opt_int(val):
    s = str(val).strip() if val is not None else ""
    return int(s) if s else None


def _clean(rows):
    for r in rows:
        for k, v in r.items():
            if isinstance(v, Decimal):
                r[k] = float(v)
            elif isinstance(v, datetime):
                r[k] = str(v)
    return rows


@nidhi_bp.route("/api/nidhi/<action>", methods=["GET", "POST"])
def nidhi_api(action):
    uid, role = session.get("user_id"), session.get("role")
    d = request.get_json(silent=True) or {}

    if action in ORG_ACTIONS and role != "organizer":
        return jsonify({"error": "Organizer login required"}), 401 if not uid else 403
    if action in PART_ACTIONS and role != "participant":
        return jsonify({"error": "Participant login required"}), 401 if not uid else 403

    try:
        # --- Events / Sessions ---
        if action == "sessions":
            mine = request.args.get("mine") == "1"
            rows = nq.list_sessions(
                search=request.args.get("q", ""),
                participant_id=uid if role == "participant" else None,
                organizer_id=uid if (mine and role == "organizer") else None,
            )
            return jsonify(_clean(rows)), 200

        if action == "session_create":
            res = nq.create_session(
                title=str(d.get("title", "")), organizer_id=uid, start_at=d.get("start_at", ""),
                venue_id=_opt_int(d.get("venue_id")), new_venue_name=str(d.get("new_venue_name", "")),
                sponsor_id=_opt_int(d.get("sponsor_id")), new_sponsor_name=str(d.get("new_sponsor_name", "")),
            )
            return jsonify({"message": "Event created", **res}), 201

        if action == "session_update":
            ok = nq.update_session(
                session_id=int(d["session_id"]), organizer_id=uid,
                title=str(d.get("title", "")), start_at=d.get("start_at", ""),
                venue_id=_opt_int(d.get("venue_id")), new_venue_name=str(d.get("new_venue_name", "")),
                sponsor_id=_opt_int(d.get("sponsor_id")), new_sponsor_name=str(d.get("new_sponsor_name", "")),
            )
            return jsonify({"message": "Event updated"} if ok else {"error": "Event not found"}), 200 if ok else 404

        if action == "session_delete":
            ok = nq.delete_session(int(d["session_id"]), uid)
            return jsonify({"message": "Event deleted"} if ok else {"error": "Event not found"}), 200 if ok else 404

        if action == "session_attend":
            nq.attend_session(uid, int(d["session_id"]))
            return jsonify({"message": "Registered for event"}), 201

        if action == "session_leave":
            ok = nq.leave_session(uid, int(d["session_id"]))
            return jsonify({"message": "Left event"} if ok else {"error": "Not registered"}), 200 if ok else 404

        # --- Hardware Inventory ---
        if action == "inventory":
            org_id = uid if (request.args.get("mine") == "1" and role == "organizer") else _opt_int(request.args.get("organizer_id"))
            rows = nq.list_inventory_items(search=request.args.get("q", ""), organizer_id=org_id)
            return jsonify(_clean(rows)), 200

        if action == "item_create":
            res = nq.create_inventory_item(
                name=str(d.get("name", "")), quantity_available=int(d["quantity_available"]),
                organizer_id=uid, requested_item_id=_opt_int(d.get("item_id")),
            )
            return jsonify({"message": "Item added", **res}), 201

        if action == "item_update":
            item_id = int(d["item_id"])
            qty = _opt_int(d.get("quantity_available"))
            if d.get("delta") is not None:
                cur = nq.get_inventory_item(item_id)
                if not cur:
                    return jsonify({"error": "Item not found"}), 404
                qty = max(0, cur["quantity_available"] + int(d["delta"]))
            ok = nq.update_inventory_item(item_id, uid, name=d.get("name"), quantity_available=qty)
            return jsonify({"message": "Item updated"} if ok else {"error": "Item not found"}), 200 if ok else 404

        if action == "item_delete":
            ok = nq.delete_inventory_item(int(d["item_id"]), uid)
            return jsonify({"message": "Item deleted"} if ok else {"error": "Item not found"}), 200 if ok else 404

        # --- Hardware Borrowing ---
        if action == "borrows":
            if role not in ("organizer", "participant"):
                return jsonify({"error": "Participant or Organizer login required"}), 401 if not uid else 403
            rows = nq.list_borrows(
                organizer_id=uid if role == "organizer" else None,
                participant_id=uid if role == "participant" else None,
                search=request.args.get("q", ""),
            )
            return jsonify(_clean(rows)), 200

        if action == "borrow_request":
            res = nq.request_borrow_item(uid, int(d["session_id"]), int(d["item_id"]), int(d.get("quantity", 1)))
            return jsonify({"message": "Borrow request submitted", **res}), 201

        if action == "borrow_cancel":
            ok = nq.cancel_borrow_request(uid, int(d["item_id"]))
            return jsonify({"message": "Request cancelled"} if ok else {"error": "Pending request not found"}), 200 if ok else 404

        if action == "borrow_approve":
            res = nq.approve_borrow_request(int(d["participant_id"]), int(d["item_id"]), uid)
            return jsonify({"message": "Request approved", **res}), 200

        if action == "borrow_reject":
            res = nq.reject_borrow_request(int(d["participant_id"]), int(d["item_id"]), uid)
            return jsonify({"message": "Request rejected", **res} if res else {"error": "Pending request not found"}), 200 if res else 404

        if action == "borrow_checkin":
            res = nq.checkin_inventory_item(int(d["participant_id"]), int(d["item_id"]), uid)
            return jsonify({"message": "Item checked in", **res} if res else {"error": "Active borrow not found"}), 200 if res else 404

        return jsonify({"error": "Unknown action"}), 404

    except PermissionError as exc:
        return jsonify({"error": str(exc)}), 403
    except (ValueError, TypeError, KeyError) as exc:
        return jsonify({"error": f"Invalid input: {exc}"}), 400