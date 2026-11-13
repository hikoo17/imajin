import { timingSafeEqual } from 'node:crypto'
import http from 'node:http'
import net from 'node:net'

const listenHost = process.env.SHARE_LISTEN_HOST || '127.0.0.1'
const listenPort = Number.parseInt(process.env.SHARE_LISTEN_PORT || '5174', 10)
const upstreamHost = process.env.SHARE_UPSTREAM_HOST || '127.0.0.1'
const upstreamPort = Number.parseInt(process.env.SHARE_UPSTREAM_PORT || '5173', 10)
const username = process.env.SHARE_USERNAME
const password = process.env.SHARE_PASSWORD

if (!username || !password) {
  throw new Error('SHARE_USERNAME and SHARE_PASSWORD are required')
}

for (const [name, port] of [
  ['SHARE_LISTEN_PORT', listenPort],
  ['SHARE_UPSTREAM_PORT', upstreamPort],
]) {
  if (!Number.isInteger(port) || port < 1 || port > 65535) {
    throw new Error(`${name} must be a valid TCP port`)
  }
}

const expectedAuthorization = Buffer.from(
  `Basic ${Buffer.from(`${username}:${password}`).toString('base64')}`,
)

function isAuthorized(authorization) {
  if (typeof authorization !== 'string') return false

  const suppliedAuthorization = Buffer.from(authorization)
  return (
    suppliedAuthorization.length === expectedAuthorization.length &&
    timingSafeEqual(suppliedAuthorization, expectedAuthorization)
  )
}

function rejectHttp(response) {
  response.writeHead(401, {
    'Cache-Control': 'no-store',
    'Content-Type': 'text/plain; charset=utf-8',
    'WWW-Authenticate': 'Basic realm="Temporary Vistra share", charset="UTF-8"',
  })
  response.end('Authentication required.\n')
}

function rejectUpgrade(socket) {
  socket.end(
    'HTTP/1.1 401 Unauthorized\r\n' +
      'Cache-Control: no-store\r\n' +
      'Connection: close\r\n' +
      'WWW-Authenticate: Basic realm="Temporary Vistra share", charset="UTF-8"\r\n' +
      'Content-Length: 0\r\n\r\n',
  )
}

function upstreamHeaders(headers) {
  const forwardedHeaders = { ...headers }
  delete forwardedHeaders.authorization
  delete forwardedHeaders['proxy-authorization']
  delete forwardedHeaders['proxy-connection']
  forwardedHeaders.host = `${upstreamHost}:${upstreamPort}`
  if (forwardedHeaders.origin) {
    forwardedHeaders.origin = `http://${upstreamHost}:${upstreamPort}`
  }
  return forwardedHeaders
}

const server = http.createServer((request, response) => {
  if (!isAuthorized(request.headers.authorization)) {
    rejectHttp(response)
    return
  }

  const proxyRequest = http.request(
    {
      host: upstreamHost,
      port: upstreamPort,
      method: request.method,
      path: request.url,
      headers: upstreamHeaders(request.headers),
    },
    (proxyResponse) => {
      response.writeHead(
        proxyResponse.statusCode || 502,
        proxyResponse.statusMessage,
        proxyResponse.headers,
      )
      proxyResponse.pipe(response)
    },
  )

  proxyRequest.on('error', (error) => {
    if (!response.headersSent) {
      response.writeHead(502, { 'Content-Type': 'text/plain; charset=utf-8' })
    }
    response.end(`Temporary share upstream error: ${error.message}\n`)
  })

  request.on('aborted', () => proxyRequest.destroy())
  request.pipe(proxyRequest)
})

server.on('upgrade', (request, socket, head) => {
  if (!isAuthorized(request.headers.authorization)) {
    rejectUpgrade(socket)
    return
  }

  const upstreamSocket = net.connect(upstreamPort, upstreamHost)

  upstreamSocket.on('connect', () => {
    const headers = upstreamHeaders(request.headers)
    const headerLines = Object.entries(headers).flatMap(([name, value]) => {
      if (Array.isArray(value)) return value.map((item) => `${name}: ${item}`)
      return value === undefined ? [] : [`${name}: ${value}`]
    })

    upstreamSocket.write(
      `${request.method} ${request.url} HTTP/${request.httpVersion}\r\n` +
        `${headerLines.join('\r\n')}\r\n\r\n`,
    )
    if (head.length > 0) upstreamSocket.write(head)

    socket.pipe(upstreamSocket)
    upstreamSocket.pipe(socket)
  })

  upstreamSocket.on('error', () => socket.destroy())
  socket.on('error', () => upstreamSocket.destroy())
})

server.listen(listenPort, listenHost, () => {
  console.log(
    `Temporary authenticated share proxy listening on http://${listenHost}:${listenPort}`,
  )
})

function close() {
  server.close(() => process.exit(0))
}

process.on('SIGINT', close)
process.on('SIGTERM', close)
