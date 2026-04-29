# api/services/hos_calculator.py
import logging

logger = logging.getLogger(__name__)

MAX_DRIVING_HOURS = 11.0
MAX_DUTY_WINDOW = 14.0
MAX_CYCLE_HOURS = 70.0
CYCLE_WINDOW_HOURS = 8 * 24.0
BREAK_AFTER_DRIVING = 8.0
BREAK_DURATION = 0.5
FUELING_INTERVAL_MILES = 1000.0
FUELING_DURATION = 0.5
PICKUP_DROPOFF_DURATION = 1.0
REST_DURATION = 10.0
RESTART_DURATION = 34.0


def run_hos_simulation(segments, current_cycle_hours, pickup_name, dropoff_name):
    tasks = []
    for idx, seg in enumerate(segments):
        tasks.append(
            {
                "type": "driving",
                "hours": float(seg["driving_hours"]),
                "miles": float(seg["distance_miles"]),
                "coords_start": seg["from_coords"],
                "coords_end": seg["to_coords"],
                "location_start": seg["from"],
                "location_end": seg["to"],
            }
        )
        if idx == 0:
            tasks.append(
                {
                    "type": "pickup",
                    "hours": PICKUP_DROPOFF_DURATION,
                    "location": pickup_name,
                    "coords": seg["to_coords"],
                }
            )
        if idx == len(segments) - 1:
            tasks.append(
                {
                    "type": "dropoff",
                    "hours": PICKUP_DROPOFF_DURATION,
                    "location": dropoff_name,
                    "coords": seg["to_coords"],
                }
            )

    if not tasks:
        return {
            "daily_logs": [],
            "total_driving_hours": 0.0,
            "total_on_duty_hours": 0.0,
            "estimated_days": 0,
            "all_stops": [],
        }

    current_time = 0.0
    current_location = segments[0]["from"] if segments else "Unknown"
    task_index = 0
    miles_since_fuel = 0.0
    all_stops = []

    # Shift clocks reset after 10 consecutive hours off duty.
    shift_start = current_time
    shift_driving = 0.0
    driving_since_break = 0.0

    # Track all on-duty intervals for cycle usage + an initial preloaded bucket.
    duty_intervals = []
    preloaded_cycle_hours = float(max(0.0, min(MAX_CYCLE_HOURS, current_cycle_hours)))
    restart_points = []

    timeline = []

    def cycle_used(now):
        if restart_points:
            last_restart = restart_points[-1]
            base = 0.0 if now >= last_restart else preloaded_cycle_hours
        else:
            base = preloaded_cycle_hours

        window_start = now - CYCLE_WINDOW_HOURS
        used = base
        for interval in duty_intervals:
            overlap_start = max(interval["start"], window_start)
            overlap_end = min(interval["end"], now)
            if overlap_end > overlap_start:
                used += overlap_end - overlap_start
        return used

    def add_timeline(status, duration, location, miles=0.0):
        nonlocal current_time
        if duration <= 0:
            return
        start = current_time
        end = current_time + duration
        timeline.append(
            {
                "start": start,
                "end": end,
                "status": status,
                "location": location,
                "miles": miles,
            }
        )
        if status in ("driving", "on_duty"):
            duty_intervals.append({"start": start, "end": end})
        current_time = end

    def add_stop(stop_type, description, coords):
        all_stops.append(
            {
                "type": stop_type,
                "location": current_location,
                "time_hours": round(current_time, 2),
                "coords": coords,
                "description": description,
            }
        )

    def start_new_shift():
        nonlocal shift_start, shift_driving, driving_since_break
        shift_start = current_time
        shift_driving = 0.0
        driving_since_break = 0.0

    def take_10h_reset():
        add_timeline("sleeper_berth", REST_DURATION, current_location)
        start_new_shift()

    def take_34h_restart():
        add_timeline("off_duty", RESTART_DURATION, current_location)
        restart_points.append(current_time)
        start_new_shift()

    while task_index < len(tasks):
        task = tasks[task_index]

        # Keep cycle legal before consuming duty/driving time.
        remaining_cycle = MAX_CYCLE_HOURS - cycle_used(current_time)
        if remaining_cycle <= 0:
            take_34h_restart()
            continue

        time_in_window = current_time - shift_start
        remaining_window = MAX_DUTY_WINDOW - time_in_window
        remaining_drive = MAX_DRIVING_HOURS - shift_driving

        if task["type"] == "driving":
            if remaining_window <= 0 or remaining_drive <= 0:
                take_10h_reset()
                continue

            # Mandatory 30-minute break after 8 cumulative driving hours.
            if driving_since_break >= BREAK_AFTER_DRIVING:
                if remaining_window < BREAK_DURATION:
                    take_10h_reset()
                    continue
                if remaining_cycle < BREAK_DURATION:
                    take_34h_restart()
                    continue
                add_timeline("on_duty", BREAK_DURATION, current_location)
                driving_since_break = 0.0
                add_stop("break", "30-minute rest break", task["coords_start"])
                continue

            segment_hours = task["hours"]
            segment_miles = task["miles"]
            if segment_hours <= 0:
                task_index += 1
                continue

            mph = segment_miles / segment_hours if segment_hours > 0 else 0.0
            hours_until_fuel = float("inf")
            if mph > 0:
                remaining_miles_before_fuel = max(0.0, FUELING_INTERVAL_MILES - miles_since_fuel)
                hours_until_fuel = remaining_miles_before_fuel / mph

            max_chunk = min(
                segment_hours,
                remaining_drive,
                remaining_window,
                remaining_cycle,
                BREAK_AFTER_DRIVING - driving_since_break,
                hours_until_fuel,
            )

            if max_chunk <= 0:
                if remaining_cycle <= 0:
                    take_34h_restart()
                else:
                    take_10h_reset()
                continue

            chunk_miles = segment_miles * (max_chunk / segment_hours)
            add_timeline("driving", max_chunk, task["location_start"], miles=chunk_miles)
            shift_driving += max_chunk
            driving_since_break += max_chunk
            miles_since_fuel += chunk_miles
            current_location = task["location_end"]

            task["hours"] = max(0.0, segment_hours - max_chunk)
            task["miles"] = max(0.0, segment_miles - chunk_miles)

            # If this chunk ended exactly at fuel threshold and drive still remains, fuel now.
            if task["hours"] > 0 and miles_since_fuel >= FUELING_INTERVAL_MILES - 1e-9:
                if remaining_window - max_chunk < FUELING_DURATION:
                    take_10h_reset()
                    continue
                if MAX_CYCLE_HOURS - cycle_used(current_time) < FUELING_DURATION:
                    take_34h_restart()
                    continue
                add_timeline("on_duty", FUELING_DURATION, current_location)
                if FUELING_DURATION >= BREAK_DURATION:
                    driving_since_break = 0.0
                miles_since_fuel = 0.0
                add_stop("fueling", "Fueling stop (30 min)", task["coords_start"])
                continue

            if task["hours"] <= 1e-9:
                task_index += 1

        else:
            task_hours = task["hours"]
            if remaining_window < task_hours:
                take_10h_reset()
                continue
            if remaining_cycle < task_hours:
                take_34h_restart()
                continue

            current_location = task["location"]
            add_timeline("on_duty", task_hours, current_location)
            if task_hours >= BREAK_DURATION:
                driving_since_break = 0.0
            add_stop(task["type"], f"{task['type'].capitalize()} (1 hour)", task["coords"])
            task_index += 1

    if timeline and timeline[-1]["end"] % 24 != 0:
        day_end = (int(timeline[-1]["end"] // 24) + 1) * 24.0
        add_timeline("off_duty", day_end - current_time, current_location)

    daily_logs = build_daily_logs(timeline)
    total_driving = sum(day["total_driving_hours"] for day in daily_logs)
    total_on_duty = sum(day["total_on_duty_hours"] for day in daily_logs)

    return {
        "daily_logs": daily_logs,
        "total_driving_hours": round(total_driving, 2),
        "total_on_duty_hours": round(total_on_duty, 2),
        "estimated_days": len(daily_logs),
        "all_stops": all_stops,
    }


def build_daily_logs(timeline):
    if not timeline:
        return []

    max_end = max(segment["end"] for segment in timeline)
    day_count = int(max_end // 24)
    daily_logs = []

    for day_idx in range(day_count):
        day_start = day_idx * 24.0
        day_end = day_start + 24.0
        entries = []
        status_totals = {"off_duty": 0.0, "sleeper_berth": 0.0, "driving": 0.0, "on_duty": 0.0}
        day_miles = 0.0

        for segment in timeline:
            overlap_start = max(segment["start"], day_start)
            overlap_end = min(segment["end"], day_end)
            if overlap_end <= overlap_start:
                continue

            clipped_duration = overlap_end - overlap_start
            clipped_start_hour = overlap_start - day_start
            clipped_end_hour = overlap_end - day_start
            status = segment["status"]

            status_totals[status] += clipped_duration
            if status == "driving" and segment.get("miles"):
                total_duration = segment["end"] - segment["start"]
                if total_duration > 0:
                    day_miles += segment["miles"] * (clipped_duration / total_duration)

            entries.append(
                {
                    "start_hour": round(clipped_start_hour, 2),
                    "end_hour": round(clipped_end_hour, 2),
                    "status": status,
                    "location": segment.get("location", ""),
                }
            )

        entries.sort(key=lambda item: item["start_hour"])
        if not entries:
            continue

        daily_logs.append(
            {
                "day_number": day_idx + 1,
                "total_driving_hours": round(status_totals["driving"], 2),
                "total_on_duty_hours": round(status_totals["driving"] + status_totals["on_duty"], 2),
                "total_miles": round(day_miles, 1),
                "entries": entries,
            }
        )

    return daily_logs