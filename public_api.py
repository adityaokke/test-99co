import json
import logging
import tornado.web
import tornado.options
import tornado.ioloop
from urllib.parse import urljoin
from tornado.httpclient import AsyncHTTPClient, HTTPRequest

# -------- Config --------
SERVICE_MAP = {
    "listings": "http://localhost:6000/listings",
    "users":    "http://localhost:6100/users",
}

HOP = {
    "connection","keep-alive","proxy-authenticate","proxy-authorization",
    "te","trailers","transfer-encoding","upgrade"
}

# -------- App / Base --------
class App(tornado.web.Application):
    def __init__(self, handlers, **kwargs):
        super().__init__(handlers, **kwargs)

class BaseHandler(tornado.web.RequestHandler):
    def set_default_headers(self):
        self.set_header("Access-Control-Allow-Origin", "*")
        self.set_header("Access-Control-Allow-Methods", "GET,POST,PUT,PATCH,DELETE,OPTIONS")
        self.set_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-Request-ID")

    def options(self, *args, **kwargs):
        self.set_status(204)
        self.finish()

    def write_json(self, obj, status_code=200):
        self.set_header("Content-Type", "application/json")
        self.set_status(status_code)
        self.write(json.dumps(obj))


async def forward_request(handler, path: str):
    # path is the segment after /public-api/, e.g. "users/123"
    baseService = SERVICE_MAP[path.split('/')[0]]

    print(f"Original URL: {handler.request.uri}, Path: {path}, BaseService: {baseService}")
    upstream = urljoin(baseService, path[len(path.split('/')[0]):])

    if handler.request.query:
        upstream = f"{upstream}?{handler.request.query}"

    # Copy headers (strip hop-by-hop)
    headers = {k: v for k, v in handler.request.headers.get_all() if k.lower() not in HOP}
    body = handler.request.body if handler.request.body else None

    print(f"Forwarding {handler.request.method} {handler.request.uri} -> {upstream}")
    # Forward request
    client = AsyncHTTPClient()
    req = HTTPRequest(
        url=upstream,
        method=handler.request.method,
        headers=headers,
        body=body,
        follow_redirects=False,
        request_timeout=10.0,
        validate_cert=True,
    )
    resp = await client.fetch(req, raise_error=False)

    # Pass-through
    handler.set_status(resp.code)
    for k, v in resp.headers.get_all():
        kl = k.lower()
        if kl not in HOP and kl != "content-length":
            handler.set_header(k, v)
    handler.finish(resp.body)


# /public-api/users
class UsersHandler(BaseHandler):
    async def post(self): await forward_request(self, self.request.uri[len("/public-api/"):])
        

# /public-api/listings
class ListingsHandler(BaseHandler):
    async def get(self): await forward_request(self, self.request.uri[len("/public-api/"):])
    async def post(self): await forward_request(self, self.request.uri[len("/public-api/"):])
        

class RedirectGateway(BaseHandler):
    async def get(self, path=""):    await forward_request(self, path)
    async def post(self, path=""):   await forward_request(self, path)
    async def put(self, path=""):    await forward_request(self, path)
    async def patch(self, path=""):  await forward_request(self, path)
    async def delete(self, path=""): await forward_request(self, path)

# /ping
class PingHandler(tornado.web.RequestHandler):
    @tornado.gen.coroutine
    def get(self):
        self.write("pong!")

def make_app(options):
    return App([
        (r"/public-api/ping", PingHandler),
        (r"/public-api/users", UsersHandler),
        (r"/public-api/listings", ListingsHandler),
        # (r"/public-api/(?P<path>.*)", RedirectGateway),
    ], debug=options.debug)

if __name__ == "__main__":
    # Define settings/options for the web app
    # Specify the port number to start the web app on (default value is port 6100)
    tornado.options.define("port", default=6200)
    # Specify whether the app should run in debug mode
    # Debug mode restarts the app automatically on file changes
    tornado.options.define("debug", default=True)

    # Read settings/options from command line
    tornado.options.parse_command_line()

    # Access the settings defined
    options = tornado.options.options

    # Create web app
    app = make_app(options)
    app.listen(options.port)
    logging.info("Starting user service. PORT: {}, DEBUG: {}".format(options.port, options.debug))

    # Start event loop
    tornado.ioloop.IOLoop.instance().start()
