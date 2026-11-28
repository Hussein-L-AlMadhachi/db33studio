from . import connections, index, query, redis, tables, tabs


def attach(app):
    app.include_router(connections.router, prefix="/api/connections")
    app.include_router(tabs.router, prefix="/api/connections")
    app.include_router(tables.router, prefix="/api")
    app.include_router(query.router, prefix="/api")
    app.include_router(redis.router, prefix="/api")
    app.include_router(index.router)
