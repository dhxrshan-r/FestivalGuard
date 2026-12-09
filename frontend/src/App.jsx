import React, { useEffect, useRef, useState } from 'react';
import {
  AppBar,
  Box,
  Button,
  Divider,
  Drawer,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Toolbar,
  Typography,
} from '@mui/material';
import DashboardIcon from '@mui/icons-material/Dashboard';
import VideocamIcon from '@mui/icons-material/Videocam';
import MapIcon from '@mui/icons-material/Map';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import AssessmentIcon from '@mui/icons-material/Assessment';
import SettingsIcon from '@mui/icons-material/Settings';
import MonitorHeartIcon from '@mui/icons-material/MonitorHeart';
import ShieldIcon from '@mui/icons-material/Shield';
import LogoutIcon from '@mui/icons-material/Logout';
import { api, buildWsUrl, getToken, setToken } from './api/client';
import StatusChip from './components/StatusChip';
import LoginPage from './pages/LoginPage';
import OverviewPage from './pages/OverviewPage';
import LiveMonitoringPage from './pages/LiveMonitoringPage';
import VenueMapPage from './pages/VenueMapPage';
import IncidentsPage from './pages/IncidentsPage';
import AnalyticsPage from './pages/AnalyticsPage';
import SettingsPage from './pages/SettingsPage';
import SystemHealthPage from './pages/SystemHealthPage';

const DRAWER_WIDTH = 248;

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: <DashboardIcon /> },
  { id: 'live', label: 'Live Monitoring', icon: <VideocamIcon /> },
  { id: 'map', label: 'Venue Map & Zones', icon: <MapIcon /> },
  { id: 'incidents', label: 'Incident Management', icon: <WarningAmberIcon /> },
  { id: 'analytics', label: 'Analytics & Reports', icon: <AssessmentIcon /> },
  { id: 'settings', label: 'Settings & Admin', icon: <SettingsIcon /> },
  { id: 'health', label: 'System Health', icon: <MonitorHeartIcon /> },
];

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [hasUsers, setHasUsers] = useState(true);
  const [user, setUser] = useState(null);
  const [page, setPage] = useState('overview');
  const [telemetrySnap, setTelemetrySnap] = useState(null);
  const wsRef = useRef(null);

  useEffect(() => {
    const init = async () => {
      try {
        const statusRes = await api.get('/auth/status');
        setHasUsers(Boolean(statusRes.data?.has_users));
        if (getToken()) {
          const meRes = await api.get('/auth/me');
          setUser(meRes.data);
        }
      } catch {
        setToken(null);
        setUser(null);
      } finally {
        setAuthReady(true);
      }
    };
    init();
  }, []);

  const refreshStatus = async () => {
    try {
      const { data } = await api.get('/monitoring/status');
      setTelemetrySnap(data);
    } catch {
      // Ignore
    }
  };

  useEffect(() => {
    if (!user) return undefined;
    refreshStatus();
    const ws = new WebSocket(buildWsUrl('/api/ws/telemetry'));
    wsRef.current = ws;
    ws.onmessage = (evt) => {
      try {
        setTelemetrySnap(JSON.parse(evt.data));
      } catch {
        // Ignore malformed frame
      }
    };
    return () => {
      ws.close();
    };
  }, [user]);

  const handleLogout = () => {
    setToken(null);
    setUser(null);
    setTelemetrySnap(null);
  };

  if (!authReady) {
    return null;
  }

  if (!user) {
    return <LoginPage hasUsers={hasUsers} onAuthenticated={(u) => setUser(u)} />;
  }

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <AppBar
        position="fixed"
        sx={{
          width: `calc(100% - ${DRAWER_WIDTH}px)`,
          ml: `${DRAWER_WIDTH}px`,
          bgcolor: '#FFFFFF',
          color: '#0F172A',
          borderBottom: '1px solid #E2E8F0',
        }}
        elevation={0}
      >
        <Toolbar sx={{ justifyContent: 'space-between' }}>
          <Typography variant="subtitle1" fontWeight={600}>
            AI-Powered Festival Safety Monitor — React + FastAPI Control Room
          </Typography>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <StatusChip label={telemetrySnap?.status || 'Offline'} />
            <Typography variant="body2" color="text.secondary">
              {user.username} ({user.role})
            </Typography>
          </Box>
        </Toolbar>
      </AppBar>

      <Drawer
        variant="permanent"
        sx={{
          width: DRAWER_WIDTH,
          flexShrink: 0,
          '& .MuiDrawer-paper': {
            width: DRAWER_WIDTH,
            boxSizing: 'border-box',
            bgcolor: '#FFFFFF',
            borderRight: '1px solid #E2E8F0',
          },
        }}
      >
        <Box sx={{ p: 2, display: 'flex', alignItems: 'center', gap: 1 }}>
          <ShieldIcon color="primary" />
          <Typography variant="h6">FestivalGuard</Typography>
        </Box>
        <Divider />
        <List sx={{ flexGrow: 1 }}>
          {NAV_ITEMS.map((item) => (
            <ListItemButton
              key={item.id}
              selected={page === item.id}
              onClick={() => setPage(item.id)}
            >
              <ListItemIcon sx={{ minWidth: 38 }}>{item.icon}</ListItemIcon>
              <ListItemText primary={item.label} />
            </ListItemButton>
          ))}
        </List>
        <Divider />
        <Box sx={{ p: 2 }}>
          <Button
            variant="outlined"
            fullWidth
            startIcon={<LogoutIcon />}
            onClick={handleLogout}
          >
            Sign Out
          </Button>
        </Box>
      </Drawer>

      <Box component="main" sx={{ flexGrow: 1, p: 3, mt: 8 }}>
        {page === 'overview' && <OverviewPage telemetrySnap={telemetrySnap} />}
        {page === 'live' && (
          <LiveMonitoringPage
            user={user}
            telemetrySnap={telemetrySnap}
            onRefreshStatus={refreshStatus}
          />
        )}
        {page === 'map' && <VenueMapPage user={user} telemetrySnap={telemetrySnap} />}
        {page === 'incidents' && <IncidentsPage user={user} />}
        {page === 'analytics' && <AnalyticsPage user={user} />}
        {page === 'settings' && <SettingsPage user={user} />}
        {page === 'health' && <SystemHealthPage />}
      </Box>
    </Box>
  );
}
