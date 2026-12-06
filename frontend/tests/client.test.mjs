import assert from 'node:assert/strict'
import test from 'node:test'

import { ApiClient, ApiError } from '../src/api/client.ts'

test('attaches the session token and serializes incident creation', async () => {
  const calls = []
  const fetcher = async (url, init) => {
    calls.push({ url, init })
    return new Response(JSON.stringify({ incident_number: 'INC-000001' }), {
      status: 201,
      headers: { 'content-type': 'application/json' },
    })
  }
  const client = new ApiClient('https://api.example', () => 'signed-token', fetcher)
  const result = await client.createIncident({ headline: 'Outage', details: 'Down', department_codes: ['UI'] })
  assert.equal(result.incident_number, 'INC-000001')
  assert.equal(calls[0].url, 'https://api.example/api/v1/incidents')
  assert.equal(calls[0].init.headers.Authorization, 'Bearer signed-token')
  assert.deepEqual(JSON.parse(calls[0].init.body), { headline: 'Outage', details: 'Down', department_codes: ['UI'] })
})

test('omits absent filters and parses structured API errors', async () => {
  let requestedUrl = ''
  const fetcher = async (url) => {
    requestedUrl = url
    return new Response(JSON.stringify({ code: 'conflict', message: 'Version changed', details: {} }), {
      status: 409,
      headers: { 'content-type': 'application/json' },
    })
  }
  const client = new ApiClient('', () => null, fetcher)
  await assert.rejects(
    client.searchIncidents({ status: 'open', department_code: undefined, limit: 25 }),
    (error) => error instanceof ApiError && error.status === 409 && error.code === 'conflict',
  )
  assert.equal(requestedUrl, '/api/v1/incidents?status=open&limit=25')
})

test('chat defaults to read-only requests', async () => {
  let body
  const fetcher = async (_url, init) => {
    body = JSON.parse(init.body)
    return new Response(JSON.stringify({ answer: 'Found', actions: [], references: [], needs_input: [] }), {
      status: 200,
      headers: { 'content-type': 'application/json' },
    })
  }
  const client = new ApiClient('', () => null, fetcher)
  await client.chat('Find open incidents')
  assert.deepEqual(body, { message: 'Find open incidents', allow_mutations: false })
})
