# ADR 0002: One Python web app with a React front end, shipped as one image

- **Status:** Accepted
- **Date:** 2026-12-22
- **Decided by:** Rick

## Context

Tankobox runs on a home server or a Mac and is used from browsers on several devices. It reads many archive and image formats, and later tasks add converting and plugins. One person looks after it, so it should be one thing to install and update.

## Decision

The server is Python: FastAPI for the API, SQLAlchemy and SQLite for storage, Pillow and the archive libraries for comics, and a separate worker process from the same code. The front end is a React and TypeScript single-page app, built into static files that the server serves. Both ship in one Docker image.

## Alternative considered: C# (ASP.NET Core) with React

**Pros**

- Faster, especially for image work.

**Cons**

- Python would still be needed in the image for the converter and tagging tools planned as plugins (KCC and ComicTagger), so the server would be in a second language.

TypeScript (Node) throughout was rejected for the same reason: one language for server and browser, but Python still in the image.

## Consequences

- Python's libraries cover the formats, and the same image can run the converters later.
- Two toolchains and two sets of dependency updates.
- API types are generated from the server's schema, and CI fails if they are out of date.
- Image work is slower than in a compiled language, so it is done in the background and cached.
- Native apps were not built. The web app has to work well on a phone.
