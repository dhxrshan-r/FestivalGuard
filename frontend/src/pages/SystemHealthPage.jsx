import React, { useEffect, useState } from 'react';
import { Box, Grid, Paper, Typography } from '@mui/material';
import { api } from '../api/client';
import StatusChip from '../components/StatusChip';

export default function SystemHealthPage() {
  const [health, setHealth] = useState(null);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const { data } = await api.get('/health');
        if (active) setHealth(data);
      } catch {
        // Ignore transient poll errors
      }
    };
    load();
    const timer = setInterval(load, 3000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  if (!health) {
    return <Typography color="text.secondary">Loading system diagnostics...</Typography>;
  }

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        System Health & Inference Diagnostics
      </Typography>

      <Grid container spacing={2}>
        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h6" gutterBottom>
              AI Pipeline & Models
            </Typography>
            <Typography variant="body2" sx={{ mb: 1 }}>
              Compute Device: <b>{health.models?.device?.toUpperCase()}</b> (
              {health.models?.cuda_available ? 'CUDA GPU' : 'CPU Fallback'})
            </Typography>
            <Typography variant="body2" sx={{ mb: 1 }}>
              Detection Model (<code>{health.models?.detection_model?.model_name}</code>):{' '}
              <b>{health.models?.detection_model?.loaded ? 'Loaded' : 'Idle'}</b>
            </Typography>
            <Typography variant="body2">
              Pose Model (<code>{health.models?.pose_model?.model_name}</code>):{' '}
              <b>{health.models?.pose_model?.loaded ? 'Loaded' : 'Idle'}</b>
            </Typography>
          </Paper>
        </Grid>

        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h6" gutterBottom>
              Stream, Database & Resources
            </Typography>
            <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 1 }}>
              <Typography variant="body2">Stream Status:</Typography>
              <StatusChip label={health.stream?.status || 'Offline'} />
            </Box>
            <Typography variant="body2">
              FPS: <b>{health.stream?.processing_fps}</b> | Last Inference:{' '}
              <b>{health.stream?.last_inference_ms} ms</b>
            </Typography>
            <Typography variant="body2">
              Frames Read / Processed / Skipped: <b>{health.stream?.total_frames_read}</b> /{' '}
              <b>{health.stream?.processed_frames}</b> / <b>{health.stream?.skipped_frames}</b>
            </Typography>
            <Typography variant="body2">
              SQLite (<code>{health.database_file}</code>):{' '}
              <b>{health.database_healthy ? 'Healthy' : 'Error'}</b>
            </Typography>
            <Typography variant="body2">
              Process RAM: <b>{health.resources?.process_ram_mb} MB</b> | System RAM:{' '}
              <b>{health.resources?.system_ram_percent}%</b> (
              {health.resources?.system_ram_used_gb} / {health.resources?.system_ram_total_gb} GB)
            </Typography>
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
