"""Registers every ATS module on the application. Called once from main.py after the core routes exist."""


def install(m):
    import health
    import jobs_ats
    import matching

    health.install(m)
    jobs_ats.install(m)
    matching.install(m)
    for name in ("pipeline", "excel_master", "sourcing", "dashboard"):
        try:
            module = __import__(name)
        except ModuleNotFoundError as exc:
            if exc.name != name:
                raise
            continue
        module.install(m)
