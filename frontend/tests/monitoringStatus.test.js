import assert from 'node:assert/strict'
import test from 'node:test'
import {
  collectorStatus, incidentActivity, iotReading, resourceHealth, securityPosture,
} from '../src/utils/monitoringStatus.js'

const collector = { collector_id: 'monitor', online: true, status: 'running' }
const healthyFeed = { status: 'ok', collectors: [collector] }
const incident = { collector_id: collector.collector_id, status: 'new', detection_state: 'active', severity: 'high' }
const overview = (security_status, priority_incident = null) => ({ security_status, priority_incident })

test('security shows normal only when both the snapshot and collectors confirm it', () => {
  assert.equal(securityPosture(overview('healthy'), healthyFeed).label, 'NORMAL')
  assert.equal(securityPosture(overview('healthy'), null).tone, 'neutral')
  assert.equal(securityPosture(null, healthyFeed).tone, 'neutral')
  assert.equal(securityPosture(null, null, true).label, 'MEMUAT')
})

test('degraded monitoring and lower-priority active incidents are warnings', () => {
  assert.equal(securityPosture(overview('healthy'), { status: 'degraded' }).tone, 'warning')
  assert.equal(securityPosture(overview('monitoring', { ...incident, severity: 'medium' }), healthyFeed).tone, 'warning')
})

test('high and critical active incidents from an online collector are alerts', () => {
  assert.equal(securityPosture(overview('elevated', incident), healthyFeed).tone, 'alert')
  assert.equal(securityPosture(overview('critical', { ...incident, severity: 'critical' }), healthyFeed).tone, 'alert')
})

test('offline monitoring never presents an old critical snapshot as a live alert', () => {
  assert.equal(securityPosture(overview('offline', incident), healthyFeed).tone, 'neutral')
  assert.equal(securityPosture(overview('critical', incident), { status: 'offline' }).tone, 'neutral')
})

test('an incident on an unconfirmed collector still calls for verification, not a live alert', () => {
  const partialFeed = { status: 'degraded', collectors: [{ ...collector, online: false }] }
  assert.equal(securityPosture(overview('critical', incident), partialFeed).label, 'INSIDEN PERLU VERIFIKASI')
  assert.equal(securityPosture(overview('critical', incident), null).tone, 'warning')
})

test('collector colors reflect liveness and collector health independently of incidents', () => {
  assert.equal(collectorStatus(collector).tone, 'normal')
  assert.equal(collectorStatus({ ...collector, status: 'degraded' }).tone, 'warning')
  assert.equal(collectorStatus({ ...collector, online: false }).tone, 'neutral')
  assert.equal(collectorStatus({ online: true, status: 'unknown' }).tone, 'neutral')
})

test('incident labels separate verified containment from active, unverified, and past detection', () => {
  assert.equal(incidentActivity(incident, collector, 'contained').tone, 'normal')
  assert.equal(incidentActivity(incident, collector, 'uncontained').tone, 'alert')
  assert.equal(incidentActivity(incident, collector).tone, 'warning')
  assert.equal(incidentActivity(incident, { ...collector, online: false }, 'uncontained').tone, 'neutral')
  assert.equal(incidentActivity({ ...incident, detection_state: 'quiet' }, collector, 'uncontained').tone, 'neutral')
  for (const status of ['resolved', 'false_positive']) {
    assert.equal(incidentActivity({ ...incident, status }, collector, 'uncontained').label, 'Riwayat')
  }
})

test('resource alerts are amber, and stale readings cannot confirm health', () => {
  assert.equal(resourceHealth('healthy', 'online').tone, 'normal')
  assert.equal(resourceHealth('critical', 'online').tone, 'warning')
  assert.equal(resourceHealth('degraded', 'online').tone, 'warning')
  assert.equal(resourceHealth('unknown', 'online').tone, 'neutral')
  assert.equal(resourceHealth('healthy', 'stale').tone, 'neutral')
  assert.equal(resourceHealth('critical', 'unknown').tone, 'neutral')
})

const alarm = { activity: 'ABNORMAL', area: 'VPS', timestamp: '2026-11-26T11:00:00.000Z' }
const neutralDevice = { activity: 'NORMAL', area: 'VPS', last_updated: '2026-11-26T10:59:59.000Z' }

test('a new abnormal event takes precedence over an older normal device reading', () => {
  assert.deepEqual(iotReading({ ...neutralDevice, security_event: alarm }), {
    activity: 'ABNORMAL', area: 'VPS', event: alarm,
  })
})

test('a recovered board takes precedence over a cached abnormal event', () => {
  for (const last_updated of [alarm.timestamp, '2026-11-26T11:00:01.000Z']) {
    assert.deepEqual(iotReading({ ...neutralDevice, last_updated, security_event: alarm }), {
      activity: 'NORMAL', area: 'VPS', event: null,
    })
  }
})

test('a collector message cannot confirm normal hardware or override an active board alarm', () => {
  const recovery = { ...alarm, activity: 'NORMAL', timestamp: '2026-11-26T11:00:01.000Z' }
  assert.equal(iotReading({ activity: 'UNKNOWN', security_event: recovery }).activity, 'UNKNOWN')
  assert.equal(iotReading({ ...neutralDevice, activity: 'ABNORMAL', security_event: recovery }).activity, 'ABNORMAL')
  assert.equal(iotReading({ ...neutralDevice, security_event: { ...alarm, timestamp: 'invalid' } }).activity, 'NORMAL')
})
