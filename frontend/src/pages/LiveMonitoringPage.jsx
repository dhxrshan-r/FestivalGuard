import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Checkbox,
  FormControlLabel,
  Grid,
  IconButton,
  MenuItem,
  Paper,
  Slider,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Tooltip,
  Typography,
} from '@mui/material';
import PlayArrowIcon from '@mui/icons-material/PlayArrow';
import PauseIcon from '@mui/icons-material/Pause';
import ReplayIcon from '@mui/icons-material/Replay';
import RepeatIcon from '@mui/icons-material/Repeat';
import StopIcon from '@mui/icons-material/Stop';
import RestartAltIcon from '@mui/icons-material/RestartAlt';
import { api, buildStreamUrl, apiErrorMessage } from '../api/client';
import StatusChip from '../components/StatusChip';
import { RISK_COLORS } from '../theme';

function formatSecs(sec) {
  const s = Math.max(0, Math.round(Number(sec || 0)));
  const mins = Math.floor(s / 60);
  const rem = s % 60;
  return `${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
}

export default function LiveMonitoringPage({ user, telemetrySnap, onRefreshStatus }) {
  const canControl = Boolean(user?.permissions?.monitor_video);
  const [samples, setSamples] = useState([]);
  const [sourceType, setSourceType] = useState('Sample Video');
  const [sampleName, setSampleName] = useState('');
  const [webcamIndex, setWebcamIndex] = useState(0);
  const [rtspUrl, setRtspUrl] = useState('');
  const [uploadFile, setUploadFile] = useState(null);
  const [error, setError] = useState('');
  const [viewMode, setViewMode] = useState('ai');
  const [streamNonce, setStreamNonce] = useState(0);
  const [scrubValue, setScrubValue] = useState(null);
  const [settings, setSettings] = useState({
    confidence_threshold: 0.35,
    frame_interval: 2,
    enable_crowd: true,
    use_tracking: true,
    enable_fall: true,
    enable_pathway: true,
    enable_motion: true,
    enable_heatmap: false,
    enable_csrnet: false,
    enable_csrnet_overlay: false,
  });
  const [registeredCameras, setRegisteredCameras] = useState([]);
  const [selectedCameraId, setSelectedCameraId] = useState('');

  useEffect(() => {
    api.get('/monitoring/samples').then(({ data }) => {
      setSamples(data);
      if (data.length > 0) setSampleName(data[0]);
    }).catch(() => {});
    api.get('/cameras').then(({ data }) => {
      const cams = data || [];
      setRegisteredCameras(cams);
      if (cams.length > 0) setSelectedCameraId(cams[0].id);
    }).catch(() => {});
    api.get('/settings').then(({ data }) => {
      if (data?.settings) setSettings((prev) => ({ ...prev, ...data.settings }));
    }).catch(() => {});
  }, []);

  const updateRuntimeToggle = async (patch) => {
    const next = { ...settings, ...patch };
    setSettings(next);
    try {
      await api.put('/settings', patch);
    } catch {
      // Non-admin operators can still view
    }
  };

  const handleStart = async () => {
    setError('');
    try {
      if (sourceType === 'Registered Camera') {
        if (!selectedCameraId) {
          setError('Please select a registered camera (or add one in Settings & Admin).');
          return;
        }
        await api.post(`/cameras/${selectedCameraId}/start-monitoring`);
      } else if (sourceType === 'Uploaded Video') {
        if (!uploadFile) {
          setError('Please choose a video file to upload.');
          return;
        }
        const formData = new FormData();
        formData.append('file', uploadFile);
        // No client timeout for uploads: large clips over remote proxies
        // (e.g. Hugging Face) routinely exceed the default 15s API timeout,
        // which surfaced as a generic "Failed to start monitoring."
        await api.post('/monitoring/upload', formData, {
          headers: { 'Content-Type': 'multipart/form-data' },
          timeout: 0,
        });
      } else {
        await api.post('/monitoring/start', {
          source_type: sourceType,
          sample_name: sampleName,
          webcam_index: Number(webcamIndex),
          rtsp_url: rtspUrl,
        });
      }
      setStreamNonce((n) => n + 1);
      onRefreshStatus?.();
    } catch (err) {
      setError(
        apiErrorMessage(
          err,
          'Failed to start monitoring. The upload/start request did not complete — ' +
            'try a shorter or smaller clip (720p H.264 MP4 recommended), then press Start again.'
        )
      );
      onRefreshStatus?.();
    }
  };

  const handleStop = async () => {
    setError('');
    await api.post('/monitoring/stop');
    onRefreshStatus?.();
  };

  const handleReset = async () => {
    setError('');
    await api.post('/monitoring/reset');
    setViewMode('ai');
    onRefreshStatus?.();
  };

  const playback = telemetrySnap?.playback || {};
  const isRunning = Boolean(telemetrySnap?.is_running);
  const isPaused = Boolean(playback.is_paused);
  const canReplay = Boolean(playback.can_replay);
  const hasSourceVideo = Boolean(playback.has_source_video);
  const durationSec = Number(playback.duration_sec || 0);
  const currentSec = scrubValue !== null ? scrubValue : Number(playback.current_sec || 0);

  const handleTogglePause = async () => {
    setError('');
    try {
      if (!isRunning && canReplay) {
        await api.post('/monitoring/replay');
        setStreamNonce((n) => n + 1);
      } else if (isPaused) {
        await api.post('/monitoring/resume');
      } else {
        await api.post('/monitoring/pause');
      }
      onRefreshStatus?.();
    } catch (err) {
      setError(apiErrorMessage(err, 'Playback action failed.'));
    }
  };

  const handleReplay = async () => {
    setError('');
    try {
      await api.post('/monitoring/replay');
      setStreamNonce((n) => n + 1);
      onRefreshStatus?.();
    } catch (err) {
      setError(apiErrorMessage(err, 'Replay failed.'));
    }
  };

  const handleSeekCommit = async (_, val) => {
    setScrubValue(null);
    try {
      await api.post('/monitoring/seek', { seconds: Number(val) });
      setStreamNonce((n) => n + 1);
      onRefreshStatus?.();
    } catch (err) {
      setError(apiErrorMessage(err, 'Seek failed.'));
    }
  };

  const handleLoopToggle = async () => {
    try {
      await api.post('/monitoring/playback', { loop: !playback.loop_playback });
      onRefreshStatus?.();
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not update loop setting.'));
    }
  };

  const handleSpeedChange = async (speed) => {
    try {
      await api.post('/monitoring/playback', { speed: Number(speed) });
      onRefreshStatus?.();
    } catch (err) {
      setError(apiErrorMessage(err, 'Could not update playback speed.'));
    }
  };
  const tel = telemetrySnap?.telemetry || {};
  const risk = tel.risk || {};
  const motion = tel.motion_result || {};
  const zoneStats = Object.values(tel.zone_stats || {});
  const pathways = Object.values(tel.pathway_results || {});
  const falls = (tel.fall_results || []).filter((f) =>
    ['Possible Fall', 'Sustained Lying Posture', 'Posture Monitoring'].includes(f.label)
  );
  const recentAlerts = telemetrySnap?.recent_alerts || [];
  const riskLevel = risk.risk_level || 'Low';

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        Live Video Monitoring Console
      </Typography>

      {error && (
        <Alert severity="error" sx={{ mb: 2 }}>
          {error}
        </Alert>
      )}

      <Paper sx={{ p: 2, mb: 2 }}>
        <Grid container spacing={2} alignItems="center">
          <Grid item xs={12} md={3}>
            <TextField
              select
              label="Video Source Type"
              fullWidth
              size="small"
              InputLabelProps={{ shrink: true }}
              value={sourceType}
              onChange={(e) => setSourceType(e.target.value)}
            >
              {[
                'Sample Video',
                'Uploaded Video',
                'Local Webcam',
                'RTSP / IP Camera URL',
                'Registered Camera',
              ].map((opt) => (
                <MenuItem key={opt} value={opt}>
                  {opt}
                </MenuItem>
              ))}
            </TextField>
          </Grid>

          <Grid item xs={12} md={5}>
            {sourceType === 'Sample Video' && (
              <TextField
                select
                label="Sample Clip"
                fullWidth
                size="small"
                InputLabelProps={{ shrink: true }}
                SelectProps={{ displayEmpty: true }}
                value={sampleName}
                onChange={(e) => setSampleName(e.target.value)}
              >
                {samples.length === 0 ? (
                  <MenuItem value="" disabled>
                    No sample clips available
                  </MenuItem>
                ) : (
                  samples.map((s) => (
                    <MenuItem key={s} value={s}>
                      {s}
                    </MenuItem>
                  ))
                )}
              </TextField>
            )}
            {sourceType === 'Uploaded Video' && (
              <Button variant="outlined" component="label" fullWidth sx={{ height: 40 }}>
                {uploadFile ? uploadFile.name : 'Choose MP4 / AVI / MOV / MKV'}
                <input
                  type="file"
                  hidden
                  accept=".mp4,.avi,.mov,.mkv"
                  onChange={(e) => setUploadFile(e.target.files?.[0] || null)}
                />
              </Button>
            )}
            {sourceType === 'Local Webcam' && (
              <TextField
                type="number"
                label="Webcam Device Index"
                fullWidth
                size="small"
                InputLabelProps={{ shrink: true }}
                value={webcamIndex}
                onChange={(e) => setWebcamIndex(e.target.value)}
              />
            )}
            {sourceType === 'RTSP / IP Camera URL' && (
              <TextField
                label="RTSP / HTTP Stream URL"
                fullWidth
                size="small"
                InputLabelProps={{ shrink: true }}
                placeholder="rtsp://user:pass@ip:554/stream"
                value={rtspUrl}
                onChange={(e) => setRtspUrl(e.target.value)}
              />
            )}
            {sourceType === 'Registered Camera' && (
              <TextField
                select
                label="Select Camera"
                fullWidth
                size="small"
                InputLabelProps={{ shrink: true }}
                SelectProps={{ displayEmpty: true }}
                value={selectedCameraId}
                onChange={(e) => setSelectedCameraId(e.target.value)}
              >
                {registeredCameras.length === 0 ? (
                  <MenuItem value="" disabled>
                    No registered cameras (add in Settings & Admin)
                  </MenuItem>
                ) : (
                  registeredCameras.map((c) => (
                    <MenuItem key={c.id} value={c.id}>
                      {c.name} ({c.status})
                    </MenuItem>
                  ))
                )}
              </TextField>
            )}
          </Grid>

          <Grid item xs={12} md={4} sx={{ display: 'flex', gap: 1, flexWrap: 'wrap' }}>
            <Button
              variant="contained"
              startIcon={<PlayArrowIcon />}
              disabled={!canControl || isRunning}
              onClick={handleStart}
            >
              Start
            </Button>
            <Button
              variant="outlined"
              color="warning"
              startIcon={<StopIcon />}
              disabled={!canControl || !isRunning}
              onClick={handleStop}
            >
              Stop
            </Button>
            <Button
              variant="outlined"
              startIcon={<RestartAltIcon />}
              disabled={!canControl}
              onClick={handleReset}
            >
              Reset
            </Button>
          </Grid>

          <Grid item xs={12} md={4}>
            <Typography variant="caption" color="text.secondary">
              Confidence Threshold: {settings.confidence_threshold}
            </Typography>
            <Slider
              size="small"
              min={0.15}
              max={0.85}
              step={0.05}
              value={Number(settings.confidence_threshold)}
              onChange={(_, v) => updateRuntimeToggle({ confidence_threshold: v })}
            />
          </Grid>

          <Grid item xs={12} md={8} sx={{ display: 'flex', flexWrap: 'wrap', gap: 1 }}>
            {[
              ['enable_crowd', 'Crowd Count'],
              ['use_tracking', 'ByteTrack'],
              ['enable_fall', 'Pose Fall'],
              ['enable_pathway', 'Pathway Block'],
              ['enable_motion', 'Optical Flow'],
              ['enable_heatmap', 'Heatmap'],
              ['enable_csrnet', 'CSRNet Dense'],
              ['enable_csrnet_overlay', 'CSRNet Overlay'],
            ].map(([key, label]) => (
              <FormControlLabel
                key={key}
                control={
                  <Checkbox
                    size="small"
                    checked={Boolean(settings[key])}
                    onChange={(e) => updateRuntimeToggle({ [key]: e.target.checked })}
                  />
                }
                label={label}
              />
            ))}
          </Grid>
        </Grid>
      </Paper>

      <Grid container spacing={2}>
        <Grid item xs={12} lg={7}>
          <Paper sx={{ p: 2 }}>
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1.5, flexWrap: 'wrap', gap: 1 }}>
              <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.25, minWidth: 0 }}>
                <StatusChip label={telemetrySnap?.status || 'Offline'} />
                <Typography
                  variant="body2"
                  color="text.secondary"
                  sx={{ fontVariantNumeric: 'tabular-nums', whiteSpace: 'nowrap' }}
                >
                  Video Time: {tel.video_timestamp || '00:00'} |{' '}
                  <Box component="span" sx={{ display: 'inline-block', minWidth: '8.5ch' }}>
                    FPS: {(telemetrySnap?.processing_fps || 0).toFixed(1)}
                  </Box>
                </Typography>
              </Box>
              {hasSourceVideo && (
                <ToggleButtonGroup
                  size="small"
                  exclusive
                  value={viewMode}
                  onChange={(_, v) => v && setViewMode(v)}
                  sx={{
                    '& .MuiToggleButton-root': {
                      px: 1.25,
                      py: 0.4,
                      fontSize: '0.75rem',
                      whiteSpace: 'nowrap',
                    },
                  }}
                >
                  <ToggleButton value="ai">AI Annotated Stream</ToggleButton>
                  <ToggleButton value="source">Original Video Player</ToggleButton>
                </ToggleButtonGroup>
              )}
            </Box>
            {telemetrySnap?.error_message && (
              <Alert severity="error" sx={{ mb: 1.5 }}>
                {telemetrySnap.error_message}
              </Alert>
            )}
            {viewMode === 'source' && hasSourceVideo ? (
              <Box
                key={`src-${streamNonce}`}
                component="video"
                controls
                autoPlay
                muted
                playsInline
                preload="auto"
                loop={Boolean(playback.loop_playback)}
                src={`${buildStreamUrl('/api/monitoring/source-video')}&v=${streamNonce}`}
                onError={() => setError('Original video could not be played in this browser.')}
                sx={{
                  width: '100%',
                  borderRadius: 1.5,
                  bgcolor: '#000',
                  maxHeight: 440,
                }}
              />
            ) : (telemetrySnap?.processed_frames || 0) > 0 || isRunning ? (
              <Box
                key={`mjpg-${streamNonce}`}
                component="img"
                src={`${buildStreamUrl('/api/monitoring/stream.mjpg')}&v=${streamNonce}`}
                alt="Live AI Safety Stream"
                sx={{
                  width: '100%',
                  borderRadius: 1.5,
                  bgcolor: '#000',
                  minHeight: 300,
                  objectFit: 'contain',
                }}
              />
            ) : (
              <Box
                sx={{
                  height: 340,
                  display: 'flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  bgcolor: '#F8FAFC',
                  borderRadius: 1.5,
                  border: '1px dashed #CBD5E1',
                }}
              >
                <Typography color="text.secondary">
                  Select a video source above and click Start to view live MJPEG + WebSocket telemetry.
                </Typography>
              </Box>
            )}

            {viewMode === 'ai' && (canReplay || (isRunning && !playback.is_live)) && (
              <Paper
                variant="outlined"
                sx={{
                  mt: 1.5,
                  px: 1.5,
                  py: 1,
                  bgcolor: '#F8FAFC',
                  display: 'flex',
                  alignItems: 'center',
                  gap: 1.5,
                  flexWrap: 'wrap',
                }}
              >
                <Tooltip title={isRunning && !isPaused ? 'Pause' : 'Play / Resume'}>
                  <span>
                    <IconButton
                      color="primary"
                      size="small"
                      disabled={!canControl}
                      onClick={handleTogglePause}
                    >
                      {isRunning && !isPaused ? <PauseIcon /> : <PlayArrowIcon />}
                    </IconButton>
                  </span>
                </Tooltip>

                <Tooltip title="Replay from 00:00">
                  <span>
                    <IconButton
                      size="small"
                      disabled={!canControl || !canReplay}
                      onClick={handleReplay}
                    >
                      <ReplayIcon />
                    </IconButton>
                  </span>
                </Tooltip>

                <Typography variant="caption" sx={{ minWidth: 82, fontWeight: 600, fontVariantNumeric: 'tabular-nums' }}>
                  {formatSecs(currentSec)} / {formatSecs(durationSec)}
                </Typography>

                <Slider
                  size="small"
                  sx={{ flexGrow: 1, minWidth: 120 }}
                  min={0}
                  max={Math.max(1, durationSec)}
                  step={0.5}
                  disabled={!canControl || durationSec <= 0}
                  value={Math.min(currentSec, Math.max(1, durationSec))}
                  onChange={(_, v) => setScrubValue(v)}
                  onChangeCommitted={handleSeekCommit}
                />

                <Tooltip title={playback.loop_playback ? 'Loop Enabled' : 'Loop Off'}>
                  <span>
                    <IconButton
                      size="small"
                      color={playback.loop_playback ? 'primary' : 'default'}
                      disabled={!canControl}
                      onClick={handleLoopToggle}
                    >
                      <RepeatIcon />
                    </IconButton>
                  </span>
                </Tooltip>

                <TextField
                  select
                  size="small"
                  label="Speed"
                  disabled={!canControl}
                  value={Number(playback.playback_speed || 1.0)}
                  onChange={(e) => handleSpeedChange(e.target.value)}
                  sx={{ width: 92 }}
                >
                  {[0.5, 1, 1.5, 2].map((spd) => (
                    <MenuItem key={spd} value={spd}>
                      {spd}x
                    </MenuItem>
                  ))}
                </TextField>
              </Paper>
            )}
          </Paper>
        </Grid>

        <Grid item xs={12} lg={5}>
          <Paper
            sx={{
              p: 2,
              mb: 2,
              borderLeft: `5px solid ${RISK_COLORS[riskLevel] || '#3B82F6'}`,
            }}
          >
            <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
              <Typography variant="subtitle2" color="text.secondary">
                OVERALL RISK LEVEL
              </Typography>
              <Typography
                variant="h6"
                sx={{ color: RISK_COLORS[riskLevel] || '#3B82F6', fontWeight: 700 }}
              >
                {riskLevel} ({risk.risk_score ?? 0}/100)
              </Typography>
            </Box>
            <Typography variant="body2" sx={{ mt: 1 }}>
              Visible People:{' '}
              <b>{telemetrySnap?.status === 'Offline' ? '—' : tel.people_count ?? '—'}</b> | Peak:{' '}
              <b>{tel.peak_count ?? 0}</b> | Trend: <b>{tel.trend_label || 'Stable'}</b>
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              Tracked (session): unique <b>{tel.unique_tracked_count ?? 0}</b> · entries{' '}
              <b>{tel.entry_count ?? 0}</b> · exits <b>{tel.exit_count ?? 0}</b>
              {tel.csrnet?.status === 'ok' && (
                <> | CSRNet dense estimate: <b>{tel.csrnet.estimated_count}</b> (experimental)</>
              )}
              {tel.csrnet?.status === 'unavailable' && <> | CSRNet: unavailable</>}
            </Typography>
            <Typography variant="body2" color="text.secondary" sx={{ mt: 0.5 }}>
              Motion: {motion.classification || 'Normal Movement'} (Intensity:{' '}
              {(motion.intensity || 0).toFixed(2)})
            </Typography>
            {(motion.counterflow_results || []).map((cf) => (
              <Alert key={`cf-${cf.zone}`} severity={cf.alert_triggered ? 'error' : 'warning'} sx={{ mt: 1 }}>
                Counter-flow in {cf.zone}: {cf.dominant_angle_deg}° vs expected{' '}
                {cf.expected_direction_deg}° ({cf.duration_sec}s)
              </Alert>
            ))}
            {(motion.bottleneck_results || []).map((bn) => (
              <Alert key={`bn-${bn.zone}`} severity={bn.alert_triggered ? 'error' : 'warning'} sx={{ mt: 1 }}>
                Potential gate bottleneck in {bn.zone}: {bn.people_count} people ({bn.duration_sec}s)
              </Alert>
            ))}
          </Paper>

          <Paper sx={{ p: 2, mb: 2 }}>
            <Typography variant="subtitle1" fontWeight={600} gutterBottom>
              Zone-wise Density
            </Typography>
            <Table size="small">
              <TableHead>
                <TableRow>
                  <TableCell>Zone</TableCell>
                  <TableCell align="right">People</TableCell>
                  <TableCell align="right">Est. Density</TableCell>
                  <TableCell>Level</TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {zoneStats.map((z) => (
                  <TableRow key={z.zone}>
                    <TableCell>{z.zone}</TableCell>
                    <TableCell align="right">{z.count}</TableCell>
                    <TableCell align="right">
                      {z.estimated_density != null ? `${z.estimated_density.toFixed(2)} /m²` : 'N/A'}
                    </TableCell>
                    <TableCell>
                      <StatusChip label={z.density_level} />
                    </TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </Paper>

          <Paper sx={{ p: 2, mb: 2 }}>
            <Typography variant="subtitle1" fontWeight={600} gutterBottom>
              Pathways & Fall Signals
            </Typography>
            {pathways.map((p) => (
              <Box key={p.zone} sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.75 }}>
                <Typography variant="body2">
                  {p.zone} ({p.occupant_count} items, {p.blocked_duration_sec}s)
                </Typography>
                <StatusChip label={p.status} />
              </Box>
            ))}
            {falls.length > 0 ? (
              falls.map((f, idx) => (
                <Alert key={idx} severity="warning" sx={{ mt: 1 }}>
                  {f.label} [{f.state || '—'}] (Track {f.track_id}) in {f.zone_name} — {f.duration_sec}s
                </Alert>
              ))
            ) : (
              <Typography variant="caption" color="text.secondary">
                No pose fall candidates detected.
              </Typography>
            )}
          </Paper>

          <Paper sx={{ p: 2 }}>
            <Typography variant="subtitle1" fontWeight={600} gutterBottom>
              Live Alert Feed
            </Typography>
            {recentAlerts.length === 0 ? (
              <Typography variant="caption" color="text.secondary">
                No alerts triggered in this session yet.
              </Typography>
            ) : (
              recentAlerts.slice(0, 4).map((al) => (
                <Alert
                  key={al.id}
                  severity={al.severity === 'Critical' || al.severity === 'High' ? 'error' : 'warning'}
                  sx={{ mb: 1 }}
                >
                  <b>{al.incident_type}</b> ({al.zone_name}): {al.description}
                </Alert>
              ))
            )}
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
