import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Grid,
  Paper,
  Typography,
} from '@mui/material';
import {
  ArcElement,
  CategoryScale,
  Chart as ChartJS,
  Filler,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js';
import { Doughnut, Line } from 'react-chartjs-2';
import { api } from '../api/client';
import StatusChip from '../components/StatusChip';
import { RISK_COLORS } from '../theme';

ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  ArcElement,
  Filler,
  Tooltip,
  Legend
);

function KpiCard({ label, value, sub, accent = '#3B82F6' }) {
  return (
    <Paper sx={{ p: 2, borderTop: `3px solid ${accent}`, height: '100%' }}>
      <Typography variant="caption" color="text.secondary" sx={{ textTransform: 'uppercase' }}>
        {label}
      </Typography>
      <Typography variant="h4" sx={{ fontWeight: 700, my: 0.5 }}>
        {value}
      </Typography>
      <Typography variant="caption" color="text.secondary">
        {sub}
      </Typography>
    </Paper>
  );
}

export default function OverviewPage({ telemetrySnap }) {
  const [incidents, setIncidents] = useState([]);
  const [metrics, setMetrics] = useState([]);

  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const [incRes, metRes] = await Promise.all([
          api.get('/incidents?limit=200'),
          api.get('/metrics?limit=200'),
        ]);
        if (!active) return;
        setIncidents(incRes.data.incidents || []);
        setMetrics(metRes.data || []);
      } catch {
        // Ignore transient poll errors
      }
    };
    load();
    const timer = setInterval(load, 4000);
    return () => {
      active = false;
      clearInterval(timer);
    };
  }, []);

  const tel = telemetrySnap?.telemetry || {};
  const risk = tel.risk || {};
  const ACTIVE_STATUSES = ['Open', 'Acknowledged', 'Assigned', 'In Progress'];
  const activeAlerts = incidents.filter((i) => ACTIVE_STATUSES.includes(i.status)).length;
  const openFalls = incidents.filter(
    (i) =>
      (i.incident_type === 'Possible Fall' || i.incident_type === 'Sustained Lying Posture') &&
      ACTIVE_STATUSES.includes(i.status)
  ).length;
  const peakPeople = Math.max(
    tel.peak_count || 0,
    ...metrics.map((m) => Number(m.people_count || 0)),
    0
  );
  const riskLevel = risk.risk_level || 'Low';

  const sevCounts = incidents.reduce((acc, i) => {
    const s = i.severity || 'Low';
    acc[s] = (acc[s] || 0) + 1;
    return acc;
  }, {});

  const lineData = {
    labels: metrics.map((m) => m.timestamp?.slice(11) || ''),
    datasets: [
      {
        label: 'Visible People',
        data: metrics.map((m) => m.people_count),
        borderColor: '#3B82F6',
        backgroundColor: 'rgba(59, 130, 246, 0.2)',
        fill: true,
        tension: 0.3,
      },
    ],
  };

  const sevKeys = Object.keys(sevCounts);
  const doughnutData = {
    labels: sevKeys,
    datasets: [
      {
        data: sevKeys.map((k) => sevCounts[k]),
        backgroundColor: sevKeys.map((k) => RISK_COLORS[k] || '#3B82F6'),
        borderWidth: 0,
      },
    ],
  };

  return (
    <Box>
      <Box sx={{ display: 'flex', alignItems: 'center', gap: 2, mb: 2, flexWrap: 'wrap' }}>
        <Typography variant="h5">Control Room Overview</Typography>
        <StatusChip label={telemetrySnap?.status || 'Offline'} />
        <Typography variant="body2" color="text.secondary">
          Source: {telemetrySnap?.source_label || 'None'} | Trend: {tel.trend_label || 'Stable'}
        </Typography>
      </Box>

      <Alert severity="info" sx={{ mb: 2 }}>
        Experimental safety-monitoring system — density values are estimates from visible detections
        and configured zone areas. All alerts require human verification before escalation.
      </Alert>

      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Visible People"
            value={telemetrySnap?.status === 'Offline' ? '—' : tel.people_count ?? '—'}
            sub={
              telemetrySnap?.status === 'Offline'
                ? 'No stream running (measurement unavailable)'
                : `Entries ${tel.entry_count ?? 0} · Exits ${tel.exit_count ?? 0} · Unique tracked ${tel.unique_tracked_count ?? 0}`
            }
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Peak Crowd Count"
            value={peakPeople}
            sub="Session / SQLite max"
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Est. Max Density"
            value={tel.max_density != null ? `${tel.max_density.toFixed(2)} /m²` : 'N/A'}
            sub="Configured zones"
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Overall Risk"
            value={riskLevel}
            sub={`Score: ${risk.risk_score ?? 0}/100`}
            accent={RISK_COLORS[riskLevel] || '#3B82F6'}
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Active Alerts"
            value={activeAlerts}
            sub={`${incidents.length} total recorded`}
            accent={activeAlerts > 0 ? '#EF4444' : '#22C55E'}
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Blocked Pathways"
            value={risk.blocked_pathways ?? 0}
            sub="Active walkway obstructions"
            accent={(risk.blocked_pathways ?? 0) > 0 ? '#F97316' : '#22C55E'}
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Fall Incidents"
            value={openFalls}
            sub="Open fall / lying alerts"
            accent={openFalls > 0 ? '#EF4444' : '#22C55E'}
          />
        </Grid>
        <Grid item xs={12} sm={6} md={3}>
          <KpiCard
            label="Processing FPS"
            value={(telemetrySnap?.processing_fps ?? 0).toFixed(1)}
            sub={`Inference: ${(telemetrySnap?.last_inference_ms ?? 0).toFixed(0)} ms`}
          />
        </Grid>
      </Grid>

      <Grid container spacing={2}>
        <Grid item xs={12} md={8}>
          <Paper sx={{ p: 2, height: 340 }}>
            <Typography variant="h6" gutterBottom>
              Crowd Count Trend
            </Typography>
            {metrics.length > 0 ? (
              <Box sx={{ height: 265 }}>
                <Line
                  data={lineData}
                  options={{ maintainAspectRatio: false, plugins: { legend: { display: false } } }}
                />
              </Box>
            ) : (
              <Typography color="text.secondary">
                Start monitoring on the Live Monitoring page to record telemetry.
              </Typography>
            )}
          </Paper>
        </Grid>

        <Grid item xs={12} md={4}>
          <Paper sx={{ p: 2, height: 340 }}>
            <Typography variant="h6" gutterBottom>
              Alert Severity Breakdown
            </Typography>
            {sevKeys.length > 0 ? (
              <Box sx={{ height: 265, display: 'flex', justifyContent: 'center' }}>
                <Doughnut data={doughnutData} options={{ maintainAspectRatio: false }} />
              </Box>
            ) : (
              <Typography color="text.secondary">No incidents recorded yet.</Typography>
            )}
          </Paper>
        </Grid>

        <Grid item xs={12}>
          <Paper sx={{ p: 2 }}>
            <Typography variant="h6" gutterBottom>
              Recent Safety Incidents
            </Typography>
            {incidents.length === 0 ? (
              <Typography color="text.secondary">No incidents logged yet.</Typography>
            ) : (
              <Grid container spacing={1.5}>
                {incidents.slice(0, 6).map((inc) => (
                  <Grid item xs={12} md={6} key={inc.id}>
                    <Paper variant="outlined" sx={{ p: 1.5, bgcolor: '#F8FAFC' }}>
                      <Box sx={{ display: 'flex', justifyContent: 'space-between', mb: 0.5 }}>
                        <Typography variant="subtitle2" fontWeight={700}>
                          {inc.incident_type} — {inc.zone_name}
                        </Typography>
                        <Box sx={{ display: 'flex', gap: 0.75 }}>
                          <StatusChip label={inc.severity} />
                          <StatusChip label={inc.status} />
                        </Box>
                      </Box>
                      <Typography variant="caption" color="text.secondary" display="block">
                        {inc.created_at} • {inc.id}
                      </Typography>
                      <Typography variant="body2" sx={{ mt: 0.5 }}>
                        {inc.description}
                      </Typography>
                    </Paper>
                  </Grid>
                ))}
              </Grid>
            )}
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
