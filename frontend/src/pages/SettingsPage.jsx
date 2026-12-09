import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  Grid,
  MenuItem,
  Paper,
  Tab,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Tabs,
  TextField,
  Typography,
} from '@mui/material';
import { api } from '../api/client';

export default function SettingsPage({ user }) {
  const canEdit = Boolean(user?.permissions?.configure_settings);
  const canManageUsers = Boolean(user?.permissions?.manage_users);

  const [tab, setTab] = useState(0);
  const [settings, setSettings] = useState({});
  const [readiness, setReadiness] = useState({});
  const [notifLogs, setNotifLogs] = useState([]);
  const [auditLogs, setAuditLogs] = useState([]);
  const [users, setUsers] = useState([]);
  const [newUser, setNewUser] = useState({ username: '', password: '', role: 'Control Room Operator' });
  const [msg, setMsg] = useState('');
  const [err, setErr] = useState('');

  const loadAll = async () => {
    try {
      const sRes = await api.get('/settings');
      setSettings(sRes.data.settings || {});
      setReadiness(sRes.data.notification_readiness || {});
      const nlRes = await api.get('/notifications/logs?limit=30');
      setNotifLogs(nlRes.data || []);
      if (user?.permissions?.view_audit_logs) {
        const alRes = await api.get('/audit-logs?limit=50');
        setAuditLogs(alRes.data || []);
      }
      if (canManageUsers) {
        const uRes = await api.get('/users');
        setUsers(uRes.data || []);
      }
    } catch {
      // Ignore role-restricted endpoints
    }
  };

  useEffect(() => {
    loadAll();
  }, []);

  const saveSettings = async () => {
    setMsg('');
    setErr('');
    try {
      const { data } = await api.put('/settings', settings);
      setSettings(data.settings);
      setReadiness(data.notification_readiness);
      setMsg('Settings saved to the configured database.');
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to save settings.');
    }
  };

  const sendTestNotifications = async () => {
    setMsg('');
    setErr('');
    try {
      await api.put('/settings', settings);
      const { data } = await api.post('/notifications/test');
      const count = (data.results || []).length;
      setMsg(`Test notification run finished (${count} channel attempts).`);
      await loadAll();
    } catch (e) {
      setErr(e.response?.data?.detail || 'Failed to send test notifications.');
    }
  };

  const createUser = async (e) => {
    e.preventDefault();
    setMsg('');
    setErr('');
    try {
      await api.post('/users', newUser);
      setNewUser({ username: '', password: '', role: 'Control Room Operator' });
      setMsg('User created.');
      await loadAll();
    } catch (ex) {
      setErr(ex.response?.data?.detail || 'Failed to create user.');
    }
  };

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        Admin Settings, Notifications & Audit Trail
      </Typography>
      {msg && <Alert severity="success" sx={{ mb: 2 }}>{msg}</Alert>}
      {err && <Alert severity="error" sx={{ mb: 2 }}>{err}</Alert>}

      <Tabs value={tab} onChange={(_, v) => setTab(v)} sx={{ mb: 2 }}>
        <Tab label="Camera & Thresholds" />
        <Tab label="Notifications" />
        <Tab label="Users" />
        <Tab label="Audit Logs" />
      </Tabs>

      {tab === 0 && (
        <Paper sx={{ p: 2 }}>
          <Grid container spacing={2}>
            {[
              ['event_name', 'Event Name'],
              ['camera_name', 'Camera Name'],
              ['rtsp_url', 'Default RTSP URL'],
            ].map(([k, label]) => (
              <Grid item xs={12} md={4} key={k}>
                <TextField
                  fullWidth
                  size="small"
                  label={label}
                  disabled={!canEdit}
                  value={settings[k] ?? ''}
                  onChange={(e) => setSettings({ ...settings, [k]: e.target.value })}
                />
              </Grid>
            ))}
            {[
              ['density_low_max', 'Low Density Max (ppl/m²)'],
              ['density_moderate_max', 'Moderate Density Max (ppl/m²)'],
              ['density_high_max', 'High Density Max (ppl/m²)'],
              ['overcrowding_persistence_sec', 'Overcrowding Persistence (s)'],
              ['pathway_blockage_duration_sec', 'Pathway Blockage Duration (s)'],
              ['fall_persistence_sec', 'Fall Persistence (s)'],
              ['motion_sensitivity', 'Motion Sensitivity (x baseline)'],
              ['counterflow_persistence_sec', 'Counter-Flow Persistence (s)'],
              ['bottleneck_duration_sec', 'Gate Bottleneck Duration (s)'],
              ['bottleneck_min_people', 'Bottleneck Min People'],
              ['enable_csrnet_interval', 'CSRNet Every Nth Frame'],
              ['alert_cooldown_sec', 'Alert Cooldown (s)'],
            ].map(([k, label]) => (
              <Grid item xs={12} sm={6} md={3} key={k}>
                <TextField
                  fullWidth
                  size="small"
                  type="number"
                  label={label}
                  disabled={!canEdit}
                  value={settings[k] ?? 0}
                  onChange={(e) => setSettings({ ...settings, [k]: Number(e.target.value) })}
                />
              </Grid>
            ))}
          </Grid>
          <Box sx={{ display: 'flex', gap: 2, flexWrap: 'wrap', mt: 1.5 }}>
            {[
              ['enable_csrnet', 'Enable CSRNet dense estimation (experimental)'],
              ['enable_csrnet_overlay', 'CSRNet density overlay on video'],
              ['enable_motion', 'Optical flow motion analysis'],
              ['enable_heatmap', 'Detection occupancy heatmap'],
            ].map(([k, label]) => (
              <FormControlLabel
                key={k}
                control={
                  <Checkbox
                    checked={Boolean(settings[k])}
                    disabled={!canEdit}
                    onChange={(e) => setSettings({ ...settings, [k]: e.target.checked })}
                  />
                }
                label={label}
              />
            ))}
          </Box>
          <Typography variant="caption" color="text.secondary">
            Thresholds are configurable engineering defaults requiring calibration for the
            venue/camera pair; they are not certified safety standards.
          </Typography>
          {canEdit && (
            <Button variant="contained" sx={{ mt: 2 }} onClick={saveSettings}>
              Save Camera & Thresholds
            </Button>
          )}
        </Paper>
      )}

      {tab === 1 && (
        <Paper sx={{ p: 2 }}>
          <Grid container spacing={2}>
            <Grid item xs={12} md={6}>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={Boolean(settings.notifications_enabled)}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings({ ...settings, notifications_enabled: e.target.checked })
                    }
                  />
                }
                label="Enable Automatic Outbound Notifications"
              />
            </Grid>
            <Grid item xs={12} md={6}>
              <TextField
                select
                size="small"
                fullWidth
                label="Minimum Severity"
                disabled={!canEdit}
                value={settings.notification_min_severity || 'High'}
                onChange={(e) =>
                  setSettings({ ...settings, notification_min_severity: e.target.value })
                }
              >
                {['Low', 'Moderate', 'High', 'Critical'].map((s) => (
                  <MenuItem key={s} value={s}>{s}</MenuItem>
                ))}
              </TextField>
            </Grid>

            <Grid item xs={12} md={6}>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={Boolean(settings.notify_email_enabled)}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings({ ...settings, notify_email_enabled: e.target.checked })
                    }
                  />
                }
                label="Email (SMTP)"
              />
              <TextField
                fullWidth
                size="small"
                label="Email Recipients (comma-separated)"
                disabled={!canEdit}
                sx={{ mb: 1 }}
                value={settings.notify_email_recipients || ''}
                onChange={(e) =>
                  setSettings({ ...settings, notify_email_recipients: e.target.value })
                }
              />
              <TextField
                fullWidth
                size="small"
                label="SMTP Host"
                disabled={!canEdit}
                value={settings.smtp_host || ''}
                onChange={(e) => setSettings({ ...settings, smtp_host: e.target.value })}
              />
            </Grid>

            <Grid item xs={12} md={6}>
              <FormControlLabel
                control={
                  <Checkbox
                    checked={Boolean(settings.notify_webhook_enabled)}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings({ ...settings, notify_webhook_enabled: e.target.checked })
                    }
                  />
                }
                label="Webhook (Slack / Teams / Siren API)"
              />
              <TextField
                fullWidth
                size="small"
                type="password"
                label="Webhook URL"
                disabled={!canEdit}
                sx={{ mb: 1 }}
                value={settings.notify_webhook_url || ''}
                onChange={(e) =>
                  setSettings({ ...settings, notify_webhook_url: e.target.value })
                }
              />
              <FormControlLabel
                control={
                  <Checkbox
                    checked={Boolean(settings.notify_twilio_sms_enabled)}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings({ ...settings, notify_twilio_sms_enabled: e.target.checked })
                    }
                  />
                }
                label={`Twilio SMS (.env SID: ${readiness['Twilio SMS']?.sid_env_set ? 'OK' : 'Missing'})`}
              />
              <TextField
                fullWidth
                size="small"
                label="Twilio SMS Recipients"
                disabled={!canEdit}
                sx={{ mb: 1 }}
                value={settings.notify_twilio_sms_to || ''}
                onChange={(e) =>
                  setSettings({ ...settings, notify_twilio_sms_to: e.target.value })
                }
              />
              <FormControlLabel
                control={
                  <Checkbox
                    checked={Boolean(settings.notify_twilio_whatsapp_enabled)}
                    disabled={!canEdit}
                    onChange={(e) =>
                      setSettings({ ...settings, notify_twilio_whatsapp_enabled: e.target.checked })
                    }
                  />
                }
                label="Twilio WhatsApp"
              />
              <TextField
                fullWidth
                size="small"
                label="WhatsApp Recipients"
                disabled={!canEdit}
                value={settings.notify_twilio_whatsapp_to || ''}
                onChange={(e) =>
                  setSettings({ ...settings, notify_twilio_whatsapp_to: e.target.value })
                }
              />
            </Grid>
          </Grid>

          {canEdit && (
            <Box sx={{ display: 'flex', gap: 2, mt: 2 }}>
              <Button variant="contained" onClick={saveSettings}>
                Save Notification Settings
              </Button>
              <Button variant="outlined" onClick={sendTestNotifications}>
                Send Test Notification
              </Button>
            </Box>
          )}

          <Typography variant="subtitle1" fontWeight={600} sx={{ mt: 3, mb: 1 }}>
            Delivery Log
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Time</TableCell>
                <TableCell>Incident</TableCell>
                <TableCell>Channel</TableCell>
                <TableCell>Status</TableCell>
                <TableCell>Detail</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {notifLogs.map((l) => (
                <TableRow key={l.id}>
                  <TableCell>{l.created_at}</TableCell>
                  <TableCell>{l.incident_id}</TableCell>
                  <TableCell>{l.channel}</TableCell>
                  <TableCell>{l.status}</TableCell>
                  <TableCell>{l.detail}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      )}

      {tab === 2 && (
        <Paper sx={{ p: 2 }}>
          {!canManageUsers ? (
            <Alert severity="info">Only Admin users can manage accounts.</Alert>
          ) : (
            <>
              <form onSubmit={createUser}>
                <Grid container spacing={2} alignItems="center" sx={{ mb: 2 }}>
                  <Grid item xs={12} sm={3}>
                    <TextField
                      size="small"
                      fullWidth
                      label="Username"
                      value={newUser.username}
                      onChange={(e) => setNewUser({ ...newUser, username: e.target.value })}
                      required
                    />
                  </Grid>
                  <Grid item xs={12} sm={3}>
                    <TextField
                      size="small"
                      fullWidth
                      type="password"
                      label="Password"
                      value={newUser.password}
                      onChange={(e) => setNewUser({ ...newUser, password: e.target.value })}
                      required
                    />
                  </Grid>
                  <Grid item xs={12} sm={4}>
                    <TextField
                      select
                      size="small"
                      fullWidth
                      label="Role"
                      value={newUser.role}
                      onChange={(e) => setNewUser({ ...newUser, role: e.target.value })}
                    >
                      {['Admin', 'Control Room Operator', 'Field Volunteer'].map((r) => (
                        <MenuItem key={r} value={r}>{r}</MenuItem>
                      ))}
                    </TextField>
                  </Grid>
                  <Grid item xs={12} sm={2}>
                    <Button type="submit" variant="contained" fullWidth>
                      Add User
                    </Button>
                  </Grid>
                </Grid>
              </form>

              <Table size="small">
                <TableHead>
                  <TableRow>
                    <TableCell>Username</TableCell>
                    <TableCell>Role</TableCell>
                    <TableCell>Created</TableCell>
                    <TableCell align="right">Action</TableCell>
                  </TableRow>
                </TableHead>
                <TableBody>
                  {users.map((u) => (
                    <TableRow key={u.username}>
                      <TableCell>{u.username}</TableCell>
                      <TableCell>{u.role}</TableCell>
                      <TableCell>{u.created_at}</TableCell>
                      <TableCell align="right">
                        {u.username !== user.username && (
                          <Button
                            size="small"
                            color="error"
                            onClick={async () => {
                              await api.delete(`/users/${u.username}`);
                              loadAll();
                            }}
                          >
                            Delete
                          </Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </>
          )}
        </Paper>
      )}

      {tab === 3 && (
        <Paper sx={{ p: 2 }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Time</TableCell>
                <TableCell>User</TableCell>
                <TableCell>Role</TableCell>
                <TableCell>Action</TableCell>
                <TableCell>Target</TableCell>
                <TableCell>Detail</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {auditLogs.map((a) => (
                <TableRow key={a.id}>
                  <TableCell>{a.created_at}</TableCell>
                  <TableCell>{a.username}</TableCell>
                  <TableCell>{a.role}</TableCell>
                  <TableCell>{a.action}</TableCell>
                  <TableCell>{a.target}</TableCell>
                  <TableCell>{a.detail}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Paper>
      )}
    </Box>
  );
}
