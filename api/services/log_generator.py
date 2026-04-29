# api/services/log_generator.py

def generate_log_grid_data(daily_logs, trip_start_hour=6):
    """
    Format simulator output for frontend rendering.
    Keeps precise duty segments while also providing a 15-minute grid.
    """
    formatted_days = []
    for day in daily_logs:
        entries = sorted(day.get("entries", []), key=lambda item: item["start_hour"])
        grid = build_quarter_hour_grid(entries)
        status_hours = calculate_status_hours(entries)

        formatted_days.append(
            {
                "day_number": day["day_number"],
                "grid": grid,
                "entries": entries,
                "totals": {
                    "off_duty": format_hours(status_hours["off_duty"]),
                    "sleeper_berth": format_hours(status_hours["sleeper_berth"]),
                    "driving": format_hours(status_hours["driving"]),
                    "on_duty": format_hours(status_hours["on_duty"]),
                },
                "total_miles": day["total_miles"],
                "total_driving_hours": day["total_driving_hours"],
                "total_on_duty_hours": day["total_on_duty_hours"],
                "remarks": generate_remarks(entries),
            }
        )

    return formatted_days


def build_quarter_hour_grid(entries):
    grid = []
    for slot in range(96):
        start = slot * 0.25
        midpoint = start + 0.125
        status = "off_duty"
        for entry in entries:
            if entry["start_hour"] <= midpoint < entry["end_hour"]:
                status = entry["status"]
                break
        grid.append({"hour": round(start, 2), "status": status})
    return grid


def calculate_status_hours(entries):
    totals = {"off_duty": 0.0, "sleeper_berth": 0.0, "driving": 0.0, "on_duty": 0.0}
    for entry in entries:
        status = entry.get("status")
        duration = max(0.0, entry["end_hour"] - entry["start_hour"])
        if status in totals:
            totals[status] += duration
    return totals


def format_hours(value):
    minutes = int(round(value * 60))
    hrs = minutes // 60
    mins = minutes % 60
    return f"{hrs:02d}:{mins:02d}"


def generate_remarks(entries):
    remarks = []
    for entry in entries:
        status_label = entry["status"].replace("_", " ").title()
        location = entry.get("location", "N/A")
        remarks.append(
            f"{format_hours(entry['start_hour'])} - {status_label} at {location}"
        )
    return remarks