import React from 'react';
import ReactDOM from 'react-dom/client';
import { Button, CssBaseline, Paper, ThemeProvider, Typography } from '@mui/material';
import 'leaflet/dist/leaflet.css';
import App from './App';
import { lightTheme } from './theme';

// Safety net: never leave the operator staring at a blank page. Any render
// error shows a recoverable message instead of unmounting the whole app.
class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props);
    this.state = { error: null };
  }

  static getDerivedStateFromError(error) {
    return { error };
  }

  render() {
    if (this.state.error) {
      return (
        <Paper sx={{ m: 4, p: 3, maxWidth: 560 }} variant="outlined">
          <Typography variant="h6" gutterBottom>
            Something went wrong loading the control room.
          </Typography>
          <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
            {String(this.state.error?.message || this.state.error)}
          </Typography>
          <Button variant="contained" onClick={() => window.location.reload()}>
            Reload
          </Button>
        </Paper>
      );
    }
    return this.props.children;
  }
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <ThemeProvider theme={lightTheme}>
      <CssBaseline />
      <ErrorBoundary>
        <App />
      </ErrorBoundary>
    </ThemeProvider>
  </React.StrictMode>
);
