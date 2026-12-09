// Asks the collector (scripts/collector.mjs, runs on the same Mac) for a screenshot plus the view hierarchy of the
// screen as it is right now. A failure here never fails the flow: the report simply misses that state.
try {
  var r = http.get('http://127.0.0.1:' + COLLECTOR_PORT + '/snap?name=' + encodeURIComponent(SNAP_NAME));
  if (!r.ok) console.log('snap ' + SNAP_NAME + ' failed: HTTP ' + r.status);
} catch (e) {
  console.log('snap ' + SNAP_NAME + ' error: ' + e);
}
