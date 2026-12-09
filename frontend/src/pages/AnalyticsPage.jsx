import React, { useEffect, useState } from 'react';
import { Box, Button, Grid, Paper, Typography } from '@mui/material';
import DownloadIcon from '@mui/icons-material/Download';
import { Bar, Line } from 'react-chartjs-2';
import {
  BarElement,
  CategoryScale,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js';
import { api } from '../api/client';

ChartJS.register(
  CategoryScale,
  LinearScale,
  BarElement,
  PointElement,
  LineElement,
  Tooltip,
  Legend
);

export default function AnalyticsPage({ user }) {
  const [metrics, setMetrics] = useState([]);
  const [incidents, setIncidents] = useState([]);
  const canExport = Boolean(user?.permissions?.export_reports);

  useEffect(() => {
    Promise.all([api.get('/metrics?limit=500'), api.get('/incidents?limit=500')])
      .then(([mRes, iRes]) => {
        setMetrics(mRes.data || []);
        setIncidents(iRes.data?.incidents || []);
      })
      .catch(() => {});
  }, []);

  const downloadBlob = async (url, filename) => {
    const res = await api.get(url, { responseType: 'blob' });
    const link = document.createElement('a');
    link.href = URL.createObjectURL(res.data);
    link.download = filename;
    link.click();
    URL.revokeObjectURL(link.href);
  };

  const typeCounts = incidents.reduce((acc, i) => {
    const t = i.incident_type || 'Unknown';
    acc[t] = (acc[t] || 0) + 1;
    return acc;
  }, {});

  return (
    <Box>
      <Typography variant="h5" gutterBottom>
        Analytics & Post-Event Safety Reports
      </Typography>

      {canExport && (
        <Paper sx={{ p: 2, mb: 2, display: 'flex', gap: 2, flexWrap: 'wrap' }}>
          <Button
            variant="contained"
            startIcon={<DownloadIcon />}
            onClick={() => downloadBlob('/reports/pdf', 'FestivalGuard_Safety_Report.pdf')}
          >
            Download PDF Safety Report
          </Button>
          <Button
            variant="outlined"
            startIcon={<DownloadIcon />}
            onClick={() => downloadBlob('/reports/incidents.csv', 'festivalguard_incidents.csv')}
          >
            Download Incidents CSV
          </Button>
          <Button
            variant="outlined"
            startIcon={<DownloadIcon />}
            onClick={() => downloadBlob('/reports/metrics.csv', 'festivalguard_metrics.csv')}
          >
            Download Metrics CSV
          </Button>
        </Paper>
      )}

      <Grid container spacing={2}>
        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2, height: 340 }}>
            <Typography variant="h6" gutterBottom>
              People Count Over Time
            </Typography>
            <Box sx={{ height: 265 }}>
              <Line
                data={{
                  labels: metrics.map((m) => m.timestamp?.slice(11) || ''),
                  datasets: [
                    {
                      label: 'Visible People',
                      data: metrics.map((m) => m.people_count),
                      borderColor: '#3B82F6',
                    },
                  ],
                }}
                options={{ maintainAspectRatio: false }}
              />
            </Box>
          </Paper>
        </Grid>

        <Grid item xs={12} md={6}>
          <Paper sx={{ p: 2, height: 340 }}>
            <Typography variant="h6" gutterBottom>
              Optical Flow Motion Intensity
            </Typography>
            <Box sx={{ height: 265 }}>
              <Line
                data={{
                  labels: metrics.map((m) => m.timestamp?.slice(11) || ''),
                  datasets: [
                    {
                      label: 'Motion Intensity',
                      data: metrics.map((m) => m.motion_intensity),
                      borderColor: '#22C55E',
                    },
                  ],
                }}
                options={{ maintainAspectRatio: false }}
              />
            </Box>
          </Paper>
        </Grid>

        <Grid item xs={12}>
          <Paper sx={{ p: 2, height: 320 }}>
            <Typography variant="h6" gutterBottom>
              Incidents by Type
            </Typography>
            <Box sx={{ height: 245 }}>
              <Bar
                data={{
                  labels: Object.keys(typeCounts),
                  datasets: [
                    {
                      label: 'Incidents',
                      data: Object.values(typeCounts),
                      backgroundColor: '#3B82F6',
                    },
                  ],
                }}
                options={{ maintainAspectRatio: false }}
              />
            </Box>
          </Paper>
        </Grid>
      </Grid>
    </Box>
  );
}
