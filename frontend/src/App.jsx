import React, { useEffect, useRef, useState } from 'react';
import {
  Alert,
  AppBar,
  Box,
  Button,
  Divider,
  Drawer,
  IconButton,
  List,
  ListItemButton,
  ListItemIcon,
  ListItemText,
  Snackbar,
  Toolbar,
  Tooltip,
  Typography,
  useMediaQuery,
  useTheme,
} from '@mui/material';
import DashboardIcon from '@mui/icons-material/Dashboard';
import VideocamIcon from '@mui/icons-material/Videocam';
import PhotoCameraIcon from '@mui/icons-material/PhotoCamera';
import MapIcon from '@mui/icons-material/Map';
import WarningAmberIcon from '@mui/icons-material/WarningAmber';
import AssessmentIcon from '@mui/icons-material/Assessment';
import SettingsIcon from '@mui/icons-material/Settings';
import MonitorHeartIcon from '@mui/icons-material/MonitorHeart';
import ShieldIcon from '@mui/icons-material/Shield';
import LogoutIcon from '@mui/icons-material/Logout';
import MenuIcon from '@mui/icons-material/Menu';
import StorageIcon from '@mui/icons-material/Storage';
import FactCheckIcon from '@mui/icons-material/FactCheck';
import VolumeUpIcon from '@mui/icons-material/VolumeUp';
import VolumeOffIcon from '@mui/icons-material/VolumeOff';
import { api, buildWsUrl, getRefreshToken, getToken, setToken } from './api/client';
import StatusChip from './components/StatusChip';
import { playAlertChime, shouldTriggerAudioCue } from './utils/alertSound';
import LoginPage from './pages/LoginPage';
import OverviewPage from './pages/OverviewPage';
import LiveMonitoringPage from './pages/LiveMonitoringPage';
import VenueMapPage from './pages/VenueMapPage';
import IncidentsPage from './pages/IncidentsPage';
import AnalyticsPage from './pages/AnalyticsPage';
import SettingsPage from './pages/SettingsPage';
import SystemHealthPage from './pages/SystemHealthPage';
import CamerasPage from './pages/CamerasPage';
import DatasetsModelsPage from './pages/DatasetsModelsPage';
import AuditLogsPage from './pages/AuditLogsPage';

const DRAWER_WIDTH = 248;
const NAVY = '#0B1F3A';

// permission: null = any authenticated user; otherwise requires that user permission.
// The backend enforces every permission independently — this only hides nav entries.
const NAV_ITEMS = [
  { id: 'overview', label: 'Overview', icon: <DashboardIcon />, permission: null },
  { id: 'live', label: 'Live Monitoring', icon: <VideocamIcon />, permission: null },
  { id: 'cameras', label: 'Camera Management', icon: <PhotoCameraIcon />, permission: 'view_cameras' },
  { id: 'map', label: 'Venue Map & Zones', icon: <MapIcon />, permission: null },
  { id: 'incidents', label: 'Incident Management', icon: <WarningAmberIcon />, permission: null },
  { id: 'analytics', label: 'Analytics & Reports', icon: <AssessmentIcon />, permission: null },
  { id: 'registry', label: 'Datasets & Models', icon: <StorageIcon />, permission: null },
  { id: 'settings', label: 'Settings & Admin', icon: <SettingsIcon />, permission: null },
  { id: 'audit', label: 'Audit Logs', icon: <FactCheckIcon />, permission: 'view_audit_logs' },
  { id: 'health', label: 'System Health', icon: <MonitorHeartIcon />, permission: null },
];

export default function App() {
  const theme = useTheme();
  const isMobile = useMediaQuery(theme.breakpoints.down('md'));
  const [mobileOpen, setMobileOpen] = useState(false);
  const [authReady, setAuthReady] = useState(false);
  const [hasUsers, setHasUsers] = useState(true);
  const [user, setUser] = useState(null);
  const [page, setPage] = useState('overview');
  const [telemetrySnap, setTelemetrySnap] = useState(null);
  const [soundEnabled, setSoundEnabled] = useState(false);
  const [alertToast, setAlertToast] = useState(null);
  const soundEnabledRef = useRef(false);
  const seenAlertIdsRef = useRef(new Set());
  const wsRef = useRef(null);

  useEffect(() => {
    soundEnabledRef.current = soundEnabled;
  }, [soundEnabled]);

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
    let cancelled = false;
    let reconnectTimer = null;
    const connect = () => {
      if (cancelled) return;
      const ws = new WebSocket(buildWsUrl('/api/ws/telemetry'));
      wsRef.current = ws;
      ws.onmessage = (evt) => {
        try {
          const parsed = JSON.parse(evt.data);
          setTelemetrySnap(parsed);
          const alerts = parsed?.recent_alerts || [];
          const fresh = alerts.find((a) => shouldTriggerAudioCue(a, seenAlertIdsRef.current));
          alerts.forEach((a) => {
            if (a?.id) seenAlertIdsRef.current.add(a.id);
          });
          if (fresh) {
            setAlertToast(fresh);
            if (soundEnabledRef.current) {
              playAlertChime(fresh.severity);
            }
          }
        } catch {
          // Ignore malformed frame
        }
      };
      ws.onclose = () => {
        if (!cancelled) reconnectTimer = setTimeout(connect, 3000);
      };
      ws.onerror = () => {
        try { ws.close(); } catch { /* ignore */ }
      };
    };
    connect();
    return () => {
      cancelled = true;
      if (reconnectTimer) clearTimeout(reconnectTimer);
      try { wsRef.current?.close(); } catch { /* ignore */ }
    };
  }, [user]);

  const handleLogout = async () => {
    try {
      await api.post('/auth/logout', { refresh_token: getRefreshToken() || undefined });
    } catch {
      // Token may already be expired; clearing locally is sufficient.
    }
    setToken(null);
    setUser(null);
    setTelemetrySnap(null);
    setPage('overview');
  };

  if (!authReady) {
    return null;
  }

  if (!user) {
    return <LoginPage hasUsers={hasUsers} onAuthenticated={(u) => setUser(u)} />;
  }

  const visibleNav = NAV_ITEMS.filter(
    (item) => !item.permission || Boolean(user.permissions?.[item.permission])
  );

  const navContent = (
    <Box sx={{ display: 'flex', flexDirection: 'column', height: '100%' }}>
      <Box sx={{ p: 2, display: 'flex', alignItems: 'center', gap: 1 }}>
        <ShieldIcon sx={{ color: '#60A5FA' }} />
        <Typography variant="h6" sx={{ color: '#FFFFFF' }}>FestivalGuard</Typography>
      </Box>
      <Divider sx={{ borderColor: 'rgba(255,255,255,0.15)' }} />
      <List sx={{ flexGrow: 1, px: 1 }}>
        {visibleNav.map((item) => (
          <ListItemButton
            key={item.id}
            selected={page === item.id}
            onClick={() => { setPage(item.id); setMobileOpen(false); }}
            sx={{
              borderRadius: 1.5,
              my: 0.25,
              color: '#CBD5E1',
              '& .MuiListItemIcon-root': { color: '#93C5FD', minWidth: 38 },
              '&.Mui-selected': {
                backgroundColor: 'rgba(59,130,246,0.35)',
                color: '#FFFFFF',
              },
              '&.Mui-selected .MuiListItemIcon-root': { color: '#FFFFFF' },
              '&:hover': { backgroundColor: 'rgba(255,255,255,0.08)' },
            }}
          >
            <ListItemIcon>{item.icon}</ListItemIcon>
            <ListItemText primary={item.label} />
          </ListItemButton>
        ))}
      </List>
      <Divider sx={{ borderColor: 'rgba(255,255,255,0.15)' }} />
      <Box sx={{ p: 2 }}>
        <Button
          variant="outlined"
          fullWidth
          startIcon={<LogoutIcon />}
          onClick={handleLogout}
          sx={{ color: '#E2E8F0', borderColor: 'rgba(255,255,255,0.3)' }}
        >
          Sign Out
        </Button>
      </Box>
    </Box>
  );

  const drawerWidth = isMobile ? 0 : DRAWER_WIDTH;

  return (
    <Box sx={{ display: 'flex', minHeight: '100vh' }}>
      <AppBar
        position="fixed"
        sx={{
          width: `calc(100% - ${drawerWidth}px)`,
          ml: `${drawerWidth}px`,
          bgcolor: '#FFFFFF',
          color: '#0F172A',
          borderBottom: '1px solid #E2E8F0',
        }}
        elevation={0}
      >
        <Toolbar sx={{ justifyContent: 'space-between' }}>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1 }}>
            {isMobile && (
              <IconButton edge="start" onClick={() => setMobileOpen(true)} aria-label="Open navigation">
                <MenuIcon />
              </IconButton>
            )}
            <Typography variant="subtitle1" fontWeight={600} noWrap>
              AI-Powered Festival Safety Monitor — Control Room
            </Typography>
          </Box>
          <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5 }}>
            <Tooltip title={soundEnabled ? 'Mute alert audio cues' : 'Enable alert audio cues'}>
              <IconButton
                size="small"
                color={soundEnabled ? 'primary' : 'default'}
                onClick={() => setSoundEnabled((prev) => !prev)}
                aria-label={soundEnabled ? 'Mute alert audio cues' : 'Enable alert audio cues'}
              >
                {soundEnabled ? <VolumeUpIcon fontSize="small" /> : <VolumeOffIcon fontSize="small" />}
              </IconButton>
            </Tooltip>
            <StatusChip label={telemetrySnap?.status || 'Offline'} />
            <Typography variant="body2" color="text.secondary" sx={{ display: { xs: 'none', sm: 'block' } }}>
              {user.username} ({user.role})
            </Typography>
          </Box>
        </Toolbar>
      </AppBar>

      {!isMobile && (
        <Drawer
          variant="permanent"
          sx={{
            width: DRAWER_WIDTH,
            flexShrink: 0,
            '& .MuiDrawer-paper': {
              width: DRAWER_WIDTH,
              boxSizing: 'border-box',
              bgcolor: NAVY,
              borderRight: '1px solid #1E3A5F',
            },
          }}
        >
          {navContent}
        </Drawer>
      )}
      <Drawer
        variant="temporary"
        open={mobileOpen}
        onClose={() => setMobileOpen(false)}
        ModalProps={{ keepMounted: true }}
        sx={{ '& .MuiDrawer-paper': { width: DRAWER_WIDTH, bgcolor: NAVY } }}
      >
        {navContent}
      </Drawer>

      <Box component="main" sx={{ flexGrow: 1, p: { xs: 1.5, sm: 3 }, mt: 8, minWidth: 0 }}>
        {page === 'overview' && <OverviewPage telemetrySnap={telemetrySnap} />}
        {page === 'live' && (
          <LiveMonitoringPage
            user={user}
            telemetrySnap={telemetrySnap}
            onRefreshStatus={refreshStatus}
          />
        )}
        {page === 'cameras' && <CamerasPage user={user} />}
        {page === 'map' && <VenueMapPage user={user} telemetrySnap={telemetrySnap} />}
        {page === 'incidents' && <IncidentsPage user={user} />}
        {page === 'analytics' && <AnalyticsPage user={user} />}
        {page === 'registry' && <DatasetsModelsPage />}
        {page === 'settings' && <SettingsPage user={user} />}
        {page === 'audit' && <AuditLogsPage />}
        {page === 'health' && <SystemHealthPage />}
      </Box>

      <Snackbar
        open={Boolean(alertToast)}
        autoHideDuration={6000}
        onClose={() => setAlertToast(null)}
        anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
      >
        <Alert
          severity={alertToast?.severity === 'Critical' ? 'error' : 'warning'}
          onClose={() => setAlertToast(null)}
          role="status"
          aria-live="assertive"
          sx={{ width: '100%' }}
        >
          {alertToast ? `${alertToast.severity}: ${alertToast.incident_type} (${alertToast.zone_name})` : ''}
        </Alert>
      </Snackbar>
    </Box>
  );
}
