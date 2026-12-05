"""Check that Bloom can reach OpenStreetMap, and see what it has looked up.

    python -m scripts.check_overpass                 # downtown San Jose
    python -m scripts.check_overpass 37.30 -121.90   # somewhere else
    python -m scripts.check_overpass --reset         # forget all lookups, so the next search refetches

With Docker:  docker compose exec api python -m scripts.check_overpass
"""
import sys
import time

from app import discovery


def check_servers(lat: float, lng: float) -> bool:
    # A small area (about 1 km) so the check is quick.
    bbox = (round(lat - 0.005, 5), round(lng - 0.006, 5), round(lat + 0.005, 5), round(lng + 0.006, 5))
    print(f"Asking each OpenStreetMap (Overpass) server for cafes around {lat}, {lng}:\n")
    any_ok = False
    for url in discovery.OVERPASS_URLS:
        t0 = time.monotonic()
        try:
            cafes = discovery.fetch_from(url, bbox, discovery.OVERPASS_HTTP_TIMEOUT_S)
            any_ok = True
            sample = ", ".join(c.name for c in cafes[:5]) or "none in this small area"
            print(f"  OK    {url}  ({time.monotonic() - t0:.1f}s, {len(cafes)} cafes: {sample})")
        except discovery.OverpassError as e:
            print(f"  FAIL  {url}  ({time.monotonic() - t0:.1f}s): {e}")
    print()
    return any_ok


def show_cells() -> None:
    from app.db import conn
    with conn() as c:
        rows = c.execute(
            """SELECT count(*) AS cells,
                      count(*) FILTER (WHERE last_error IS NOT NULL) AS failed,
                      count(*) FILTER (WHERE cafe_count = 0) AS empty,
                      coalesce(sum(cafe_count), 0) AS cafes_seen,
                      max(last_error) AS an_error
               FROM discovered_cells""").fetchone()
        added = c.execute("SELECT count(*) AS n FROM cafes WHERE source = 'osm'").fetchone()["n"]
    print(f"Database: {rows['cells']} map areas looked up, {rows['failed']} waiting to retry after a failure, "
          f"{rows['empty']} with no cafes; {added} cafes added from OpenStreetMap.")
    if rows["an_error"]:
        print(f"  Example error: {rows['an_error'][:300]}")


def reset() -> None:
    from app.db import conn
    with conn() as c:
        n = c.execute("DELETE FROM discovered_cells").rowcount
    print(f"Forgot {n} map areas. The next search in each area will look it up again. "
          "Cafes already added are kept.")


def main(argv: list[str]) -> int:
    if "--reset" in argv:
        reset()
        return 0
    nums = [a for a in argv if not a.startswith("--")]
    lat, lng = (float(nums[0]), float(nums[1])) if len(nums) >= 2 else (37.3352, -121.8811)
    ok = check_servers(lat, lng)
    try:
        show_cells()
    except Exception as e:  # no database configured, e.g. run outside Docker
        print(f"(Couldn't read the database: {e})")
    if not ok:
        print("\nNo server answered. Check this computer's internet connection, firewall or VPN.")
    return 0 if ok else 1


if __name__ == "__main__":
    from app.db import close_pool
    try:
        code = main(sys.argv[1:])
    finally:
        close_pool()  # otherwise the pool's threads print warnings on exit
    sys.exit(code)
