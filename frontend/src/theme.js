import { createTheme } from '@mui/material/styles';

export const RISK_COLORS = {
  Low: '#16A34A',
  Moderate: '#CA8A04',
  High: '#EA580C',
  Critical: '#DC2626',
};

export const STATUS_COLORS = {
  Active: '#16A34A',
  Processing: '#2563EB',
  Paused: '#CA8A04',
  Completed: '#0284C7',
  Offline: '#64748B',
  Open: '#DC2626',
  Acknowledged: '#CA8A04',
  Assigned: '#EA580C',
  'In Progress': '#2563EB',
  Resolved: '#16A34A',
  Closed: '#475569',
  Dismissed: '#64748B',
  Clear: '#16A34A',
  'Partially Occupied': '#CA8A04',
  Blocked: '#DC2626',
};

export const lightTheme = createTheme({
  palette: {
    mode: 'light',
    primary: { main: '#4F46E5' },
    secondary: { main: '#2563EB' },
    background: {
      default: '#F1F5F9',
      paper: '#FFFFFF',
    },
    text: {
      primary: '#0F172A',
      secondary: '#475569',
    },
    divider: '#E2E8F0',
  },
  shape: {
    borderRadius: 10,
  },
  typography: {
    fontFamily: '"Inter", "Segoe UI", Roboto, sans-serif',
    h5: { fontWeight: 700, color: '#0F172A' },
    h6: { fontWeight: 600, color: '#0F172A' },
  },
  components: {
    MuiPaper: {
      styleOverrides: {
        root: {
          backgroundImage: 'none',
          border: '1px solid #E2E8F0',
          boxShadow: '0 1px 3px rgba(15, 23, 42, 0.06)',
        },
      },
    },
    MuiListItemButton: {
      styleOverrides: {
        root: {
          borderRadius: 8,
          margin: '2px 8px',
          '&.Mui-selected': {
            backgroundColor: 'rgba(79, 70, 229, 0.10)',
            color: '#4F46E5',
            '& .MuiListItemIcon-root': {
              color: '#4F46E5',
            },
          },
        },
      },
    },
    MuiButton: {
      styleOverrides: {
        root: { textTransform: 'none', fontWeight: 600 },
      },
    },
  },
});
