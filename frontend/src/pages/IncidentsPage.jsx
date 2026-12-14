import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Grid,
  MenuItem,
  Paper,
  TextField,
  Typography,
} from '@mui/material';
import { api } from '../api/client';
import StatusChip from '../components/StatusChip';

const SEVERITIES = ['All', 'Low', 'Moderate', 'High', 'Critical'];
const STATUSES = ['All', 'Open', 'Acknowledged', 'Assigned', 'In Progress', 'Resolved', 'Closed', 'Dismissed'];

export default function IncidentsPage({ user }) {
  const [incidents, setIncidents] = useState([]);
  const [respTimes, setRespTimes] = useState({});
  const [sevFilter, setSevFilter] = useState('All');
  const [statusFilter, setStatusFilter] = useState('All');
  const [search, setSearch] = useState('');
  const [assignees, setAssignees] = useState({});
  const [notes, setNotes] = useState({});
  const [feedback, setFeedback] = useState('');

  const perms = user?.permissions || {};

  const loadIncidents = async () => {
    const params = new URLSearchParams();
    if (sevFilter !== 'All') params.set('severity', sevFilter);
    if (statusFilter !== 'All') params.set('status', statusFilter);
    if (search.trim()) params.set('search', search.trim());
    const { data } = await api.get(`/incidents?${params.toString()}`);
    setIncidents(data.incidents || []);
    setRespTimes(data.response_times || {});
  };

  useEffect(() => {
    loadIncidents();
  }, [sevFilter, statusFilter]);

  const runAction = async (fn, msg) => {
    setFeedback('');
    await fn();
    setFeedback(msg);
    await loadIncidents();
  };

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        Incident Management & Response Workflow
      </Typography>

      {feedback && (
        <Alert severity="info" sx={{ mb: 2 }} onClose={() => setFeedback('')}>
          {feedback}
        </Alert>
      )}

      <Paper sx={{ p: 2, mb: 2 }}>
        <Grid container spacing={2} alignItems="center">
          <Grid item xs={12} sm={3}>
            <TextField
              select
              label="Severity"
              fullWidth
              size="small"
              value={sevFilter}
              onChange={(e) => setSevFilter(e.target.value)}
            >
              {SEVERITIES.map((s) => (
                <MenuItem key={s} value={s}>{s}</MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={3}>
            <TextField
              select
              label="Status"
              fullWidth
              size="small"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              {STATUSES.map((s) => (
                <MenuItem key={s} value={s}>{s}</MenuItem>
              ))}
            </TextField>
          </Grid>
          <Grid item xs={12} sm={4}>
            <TextField
              label="Search ID / Zone / Keyword"
              fullWidth
              size="small"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </Grid>
          <Grid item xs={12} sm={2}>
            <Button variant="contained" fullWidth onClick={loadIncidents}>
              Refresh
            </Button>
          </Grid>
        </Grid>

        <Box sx={{ display: 'flex', gap: 3, mt: 2, flexWrap: 'wrap' }}>
          <Typography variant="body2">
            Total Shown: <b>{incidents.length}</b>
          </Typography>
          <Typography variant="body2">
            Avg Ack Time:{' '}
            <b>{respTimes.avg_ack_seconds != null ? `${respTimes.avg_ack_seconds}s` : 'N/A'}</b>
          </Typography>
          <Typography variant="body2">
            Avg Resolution Time:{' '}
            <b>
              {respTimes.avg_resolve_seconds != null ? `${respTimes.avg_resolve_seconds}s` : 'N/A'}
            </b>
          </Typography>
        </Box>
      </Paper>

      {incidents.length === 0 ? (
        <Alert severity="info">No incidents match the selected filters.</Alert>
      ) : (
        incidents.map((inc) => {
          const snapFilename = inc.snapshot_path ? inc.snapshot_path.split('/').pop() : null;
          const clipFilename = inc.clip_path ? inc.clip_path.split('/').pop() : null;
          return (
            <Paper key={inc.id} sx={{ p: 2, mb: 2 }}>
              <Box sx={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', mb: 1.5 }}>
                <Box>
                  <Typography variant="h6">
                    {inc.incident_type}{' '}
                    <Typography component="span" variant="caption" color="text.secondary">
                      {inc.id}
                    </Typography>
                  </Typography>
                  <Typography variant="caption" color="text.secondary">
                    Camera: {inc.camera_name} | Zone: {inc.zone_name} | Created: {inc.created_at}
                  </Typography>
                </Box>
                <Box sx={{ display: 'flex', gap: 1, alignItems: 'center' }}>
                  <StatusChip label={inc.severity} />
                  <StatusChip label={inc.status} />
                </Box>
              </Box>

              <Grid container spacing={2}>
                <Grid item xs={12} md={5}>
                  <Typography variant="body2" sx={{ mb: 1 }}>
                    {inc.description}
                  </Typography>
                  <Alert severity="info" sx={{ mb: 1 }}>
                    <b>Recommended Action:</b> {inc.recommended_action}
                  </Alert>
                  {inc.assigned_to && (
                    <Typography variant="body2">
                      <b>Assigned To:</b> {inc.assigned_to}
                    </Typography>
                  )}
                  {inc.resolution_notes && (
                    <Typography variant="body2" color="text.secondary">
                      <b>Resolution Notes:</b> {inc.resolution_notes}
                    </Typography>
                  )}
                </Grid>

                <Grid item xs={12} md={3}>
                  {snapFilename ? (
                    <Box
                      component="img"
                      src={`/snapshots/${snapFilename}`}
                      alt="Incident Snapshot"
                      sx={{ width: '100%', borderRadius: 1, border: '1px solid #E2E8F0', mb: clipFilename ? 1 : 0 }}
                    />
                  ) : (
                    <Typography variant="caption" color="text.secondary" display="block">
                      No snapshot captured.
                    </Typography>
                  )}
                  {clipFilename && (
                    <Box
                      component="video"
                      src={`/clips/${clipFilename}`}
                      controls
                      preload="metadata"
                      aria-label={`Incident ${inc.id} video clip`}
                      sx={{ width: '100%', borderRadius: 1, border: '1px solid #E2E8F0' }}
                    />
                  )}
                </Grid>

                <Grid item xs={12} md={4} sx={{ display: 'flex', flexDirection: 'column', gap: 1 }}>
                  {inc.status === 'Open' && perms.acknowledge_incident && (
                    <Button
                      variant="outlined"
                      onClick={() =>
                        runAction(
                          () => api.post(`/incidents/${inc.id}/acknowledge`),
                          `Acknowledged ${inc.id}`
                        )
                      }
                    >
                      Acknowledge
                    </Button>
                  )}

                  {inc.status !== 'Resolved' && perms.assign_incident && (
                    <Box sx={{ display: 'flex', gap: 1 }}>
                      <TextField
                        size="small"
                        fullWidth
                        placeholder="Volunteer / operator"
                        value={assignees[inc.id] ?? inc.assigned_to ?? ''}
                        onChange={(e) => setAssignees({ ...assignees, [inc.id]: e.target.value })}
                      />
                      <Button
                        variant="outlined"
                        onClick={() =>
                          runAction(
                            () =>
                              api.post(`/incidents/${inc.id}/assign`, {
                                assigned_to: assignees[inc.id] || inc.assigned_to || '',
                              }),
                            `Assigned ${inc.id}`
                          )
                        }
                      >
                        Assign
                      </Button>
                    </Box>
                  )}

                  {inc.status !== 'Resolved' && perms.send_notifications && (
                    <Button
                      variant="outlined"
                      color="warning"
                      onClick={() =>
                        runAction(async () => {
                          const { data } = await api.post(`/incidents/${inc.id}/notify`);
                          const sent = (data.results || []).filter((r) => r.status === 'Sent').length;
                          setFeedback(
                            `Notification escalation for ${inc.id}: ${sent}/${(data.results || []).length} sent.`
                          );
                        }, `Triggered multi-channel escalation for ${inc.id}`)
                      }
                    >
                      Send / Escalate Alert
                    </Button>
                  )}

                  {inc.status !== 'Resolved' && inc.status !== 'Dismissed' && inc.status !== 'Closed' && perms.resolve_incident && (
                    <Button
                      variant="outlined"
                      onClick={() =>
                        runAction(
                          () => api.post(`/incidents/${inc.id}/status`, { status: 'In Progress' }),
                          `Marked ${inc.id} In Progress`
                        )
                      }
                    >
                      Mark In Progress
                    </Button>
                  )}

                  {inc.status !== 'Resolved' && inc.status !== 'Dismissed' && inc.status !== 'Closed' && perms.assign_incident && (
                    <Box sx={{ display: 'flex', gap: 1 }}>
                      <TextField
                        size="small"
                        fullWidth
                        placeholder="False-positive reason..."
                        value={notes[inc.id] || ''}
                        onChange={(e) => setNotes({ ...notes, [inc.id]: e.target.value })}
                      />
                      <Button
                        variant="outlined"
                        color="error"
                        onClick={() =>
                          runAction(
                            () =>
                              api.post(`/incidents/${inc.id}/dismiss`, {
                                reason: notes[inc.id] || 'Dismissed by operator',
                              }),
                            `Dismissed ${inc.id}`
                          )
                        }
                      >
                        Dismiss
                      </Button>
                    </Box>
                  )}

                  {inc.status !== 'Resolved' && inc.status !== 'Dismissed' && inc.status !== 'Closed' && perms.resolve_incident && (
                    <Box sx={{ display: 'flex', gap: 1 }}>
                      <TextField
                        size="small"
                        fullWidth
                        placeholder="Resolution notes..."
                        value={notes[inc.id] || ''}
                        onChange={(e) => setNotes({ ...notes, [inc.id]: e.target.value })}
                      />
                      <Button
                        variant="contained"
                        color="success"
                        onClick={() =>
                          runAction(
                            () =>
                              api.post(`/incidents/${inc.id}/resolve`, {
                                resolution_notes: notes[inc.id] || '',
                              }),
                            `Resolved ${inc.id}`
                          )
                        }
                      >
                        Resolve
                      </Button>
                    </Box>
                  )}
                </Grid>
              </Grid>
            </Paper>
          );
        })
      )}
    </Box>
  );
}
