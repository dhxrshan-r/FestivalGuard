import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Chip,
  FormControlLabel,
  Grid,
  MenuItem,
  Paper,
  Switch,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';
import { api, apiErrorMessage, buildStreamUrl } from '../api/client';

const SOURCE_TYPES = ['Sample Video', 'Local Webcam', 'RTSP / IP Camera URL', 'Uploaded Video'];

export default function CamerasPage({ user }) {
  const canManage = Boolean(user?.permissions?.manage_cameras);
  const canControl = Boolean(user?.permissions?.monitor_video);
  const [cameras, setCameras] = useState([]);
  const [samples, setSamples] = useState([]);
  const [poolInfo, setPoolInfo] = useState({ active_count: 0, max_active_streams: 2, streams: [] });
  const [error, setError] = useState('');
  const [msg, setMsg] = useState('');
  const [form, setForm] = useState({
    name: '',
    source_type: 'Sample Video',
    source_ref: '',
    enabled: true,
  });

  const load = async () => {
    try {
      const [{ data: cams }, { data: smp }, { data: pool }] = await Promise.all([
        api.get('/cameras'),
        api.get('/monitoring/samples'),
        api.get('/streams').catch(() => ({ data: { active_count: 0, max_active_streams: 2, streams: [] } })),
      ]);
      setCameras(cams || []);
      setSamples(smp || []);
      if (pool) setPoolInfo(pool);
      if ((smp || []).length > 0) {
        setForm((f) => (f.source_ref ? f : { ...f, source_ref: smp[0] }));
      }
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to load cameras.'));
    }
  };

  useEffect(() => {
    load();
    const timer = setInterval(() => {
      api.get('/streams').then(({ data }) => setPoolInfo(data)).catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, []);

  const act = async (fn, successMsg) => {
    setError('');
    setMsg('');
    try {
      const out = await fn();
      if (successMsg) setMsg(successMsg);
      await load();
      return out;
    } catch (err) {
      setError(apiErrorMessage(err, 'Operation failed.'));
      return null;
    }
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    await act(() => api.post('/cameras', form), 'Camera registered (status Offline until a frame is verified).');
  };

  const handleTest = async (cam) => {
    const res = await act(() => api.post(`/cameras/${cam.id}/test-connection`), null);
    if (res) {
      setMsg(
        res.data.online
          ? `${cam.name}: Online — ${res.data.detail} (${res.data.latency_ms} ms)`
          : `${cam.name}: Offline — ${res.data.detail}`
      );
    }
  };

  return (
    <Box>
      <Typography variant="h5" gutterBottom>Camera Management</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        A camera is only marked <b>Online</b> after a readable frame is verified by
        “Test Connection”. Credentials in stream URLs are masked in this UI and never
        shown in full.
      </Typography>
      {msg && <Alert severity="success" sx={{ mb: 2 }}>{msg}</Alert>}
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}

      {canManage && (
        <Paper sx={{ p: 2, mb: 2 }}>
          <Typography variant="subtitle1" fontWeight={600} gutterBottom>Register Camera</Typography>
          <form onSubmit={handleCreate}>
            <Grid container spacing={2} alignItems="center">
              <Grid item xs={12} sm={6} md={4} lg>
                <TextField fullWidth size="small" label="Camera Name" required
                  value={form.name}
                  onChange={(e) => setForm({ ...form, name: e.target.value })} />
              </Grid>
              <Grid item xs={12} sm={6} md={4} lg>
                <TextField select fullWidth size="small" label="Source Type"
                  value={form.source_type}
                  onChange={(e) => setForm({ ...form, source_type: e.target.value, source_ref: form.source_type === 'Sample Video' ? (samples[0] || '') : '' })}>
                  {SOURCE_TYPES.map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                </TextField>
              </Grid>
              <Grid item xs={12} sm={12} md={4} lg>
                {form.source_type === 'Sample Video' ? (
                  <TextField select fullWidth size="small" label="Sample Clip"
                    value={form.source_ref}
                    onChange={(e) => setForm({ ...form, source_ref: e.target.value })}>
                    {samples.map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
                  </TextField>
                ) : (
                  <TextField fullWidth size="small"
                    label={form.source_type === 'Local Webcam' ? 'Webcam Index (e.g. 0)' : 'Source Reference / URL'}
                    value={form.source_ref}
                    onChange={(e) => setForm({ ...form, source_ref: e.target.value })} />
                )}
              </Grid>
              <Grid item xs={12} lg="auto">
                <Box sx={{ display: 'flex', alignItems: 'center', justifyContent: { xs: 'space-between', lg: 'flex-end' }, gap: 2 }}>
                  <FormControlLabel
                    sx={{ m: 0, whiteSpace: 'nowrap' }}
                    control={<Switch checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />}
                    label="Enabled" />
                  <Button type="submit" variant="contained" sx={{ whiteSpace: 'nowrap', px: 3 }}>
                    Add Camera
                  </Button>
                </Box>
              </Grid>
            </Grid>
          </form>
        </Paper>
      )}

      <Paper sx={{ p: 2 }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="subtitle1" fontWeight={600}>Registered Cameras ({cameras.length})</Typography>
          <Button size="small" variant="outlined" onClick={() => act(load, null)}>Refresh</Button>
        </Box>
        {cameras.length === 0 ? (
          <Typography color="text.secondary">No cameras registered yet.</Typography>
        ) : (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Name</TableCell><TableCell>Source</TableCell><TableCell>Reference</TableCell>
                <TableCell>Status</TableCell><TableCell>Last Seen</TableCell><TableCell align="right">Actions</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {cameras.map((c) => (
                <TableRow key={c.id}>
                  <TableCell>{c.name}</TableCell>
                  <TableCell>{c.source_type}</TableCell>
                  <TableCell>{c.source_ref_masked || '—'}</TableCell>
                  <TableCell><Chip size="small" label={c.enabled ? c.status : 'Disabled'}
                    color={c.enabled && c.status === 'Online' ? 'success' : 'default'} /></TableCell>
                  <TableCell>{c.last_seen_at || '—'}</TableCell>
                  <TableCell align="right">
                    <Box sx={{ display: 'flex', gap: 0.5, justifyContent: 'flex-end', flexWrap: 'wrap' }}>
                      <Button size="small" variant="outlined" onClick={() => handleTest(c)}>Test</Button>
                      <Button size="small" variant="contained" disabled={!canControl || !c.enabled}
                        onClick={() => act(() => api.post(`/cameras/${c.id}/start-monitoring`), `${c.name} monitoring started.`)}>Monitor</Button>
                      <Button size="small" variant="outlined" color="secondary" disabled={!canControl || !c.enabled}
                        onClick={() => act(() => api.post(`/streams/${c.id}/start`), `${c.name} added to multi-stream pool.`)}>+ Pool</Button>
                      <Button size="small" variant="outlined" color="warning" disabled={!canControl}
                        onClick={() => act(() => api.post(`/cameras/${c.id}/stop-monitoring`), `${c.name} monitoring stopped.`)}>Stop</Button>
                      {canManage && (
                        <Button size="small" color="error"
                          onClick={() => { if (window.confirm(`Delete camera ${c.name}?`)) act(() => api.delete(`/cameras/${c.id}`), 'Camera deleted.'); }}>
                          Delete
                        </Button>
                      )}
                    </Box>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
        <Typography variant="caption" color="text.secondary" sx={{ display: 'block', mt: 1 }}>
          “Monitor” switches the primary Live Monitoring engine. “+ Pool” runs up to{' '}
          {poolInfo.max_active_streams} isolated camera workers concurrently (bounded by CPU/RAM budget).
        </Typography>
      </Paper>

      <Paper sx={{ p: 2, mt: 2 }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5 }}>
          <Typography variant="subtitle1" fontWeight={600}>
            Multi-Camera Stream Pool ({poolInfo.active_count} / {poolInfo.max_active_streams} active)
          </Typography>
          <Button size="small" variant="outlined" onClick={() => api.get('/streams').then(({ data }) => setPoolInfo(data)).catch(() => {})}>
            Refresh Pool
          </Button>
        </Box>
        {(poolInfo.streams || []).length === 0 ? (
          <Typography variant="body2" color="text.secondary">
            No pooled streams active. Click “+ Pool” on up to {poolInfo.max_active_streams} cameras above to monitor them simultaneously.
          </Typography>
        ) : (
          <Grid container spacing={2}>
            {poolInfo.streams.map((st) => (
              <Grid item xs={12} md={6} key={st.camera_id}>
                <Paper variant="outlined" sx={{ p: 1.5 }}>
                  <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1, gap: 1, flexWrap: 'wrap' }}>
                    <Typography variant="subtitle2" fontWeight={600}>{st.camera_name}</Typography>
                    <Box sx={{ display: 'flex', gap: 0.5, alignItems: 'center' }}>
                      <Chip size="small" label={st.status} color={st.is_running ? 'success' : 'default'} />
                      <Chip size="small" label={`People: ${st.people_count}`} />
                      <Chip size="small" label={`${st.processing_fps} FPS`} />
                      <Chip size="small" label={st.risk_level} color={st.risk_level === 'Critical' ? 'error' : st.risk_level === 'High' ? 'warning' : 'default'} />
                      {canControl && (
                        <Button size="small" color="warning" onClick={() => act(() => api.post(`/streams/${st.camera_id}/stop`), `${st.camera_name} pool stream stopped.`)}>
                          Stop
                        </Button>
                      )}
                    </Box>
                  </Box>
                  {st.is_running && (
                    <Box
                      component="img"
                      src={buildStreamUrl(`/api/streams/${st.camera_id}/stream.mjpg`)}
                      alt={`${st.camera_name} live feed`}
                      sx={{ width: '100%', maxHeight: 260, objectFit: 'contain', borderRadius: 1, bgcolor: '#0F172A' }}
                    />
                  )}
                </Paper>
              </Grid>
            ))}
          </Grid>
        )}
      </Paper>
    </Box>
  );
}
