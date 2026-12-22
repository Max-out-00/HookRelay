# HookRelay

## Description:-

HookRelay accepts events from an application and delivers them as signed HTTP requests to other servers. It stores each event before sending, retries failed deliveries and recovers work from crashed workers. It's built with Python, FastAPI and PostgreSQL.