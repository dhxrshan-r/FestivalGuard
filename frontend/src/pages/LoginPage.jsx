import React, { useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Paper,
  TextField,
  Typography,
} from '@mui/material';
import ShieldIcon from '@mui/icons-material/Shield';
import { api, setToken, apiErrorMessage } from '../api/client';

export default function LoginPage({ hasUsers, onAuthenticated }) {
  const [username, setUsername] = useState(hasUsers ? '' : 'admin');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  const handleSubmit = async (e) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    try {
      const endpoint = hasUsers ? '/auth/login' : '/auth/bootstrap-admin';
      const { data } = await api.post(endpoint, { username, password });
      setToken(data.access_token, data.refresh_token);
      onAuthenticated(data.user);
    } catch (err) {
      setError(apiErrorMessage(err, 'Authentication failed.'));
    } finally {
      setLoading(false);
    }
  };

  return (
    <Box
      sx={{
        minHeight: '100vh',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'center',
        p: 2,
      }}
    >
      <Paper sx={{ p: 4, maxWidth: 420, width: '100%' }}>
        <Box sx={{ display: 'flex', alignItems: 'center', gap: 1.5, mb: 2 }}>
          <ShieldIcon color="primary" sx={{ fontSize: 36 }} />
          <Box>
            <Typography variant="h5">FestivalGuard AI</Typography>
            <Typography variant="body2" color="text.secondary">
              Production Control Room (JWT + RBAC)
            </Typography>
          </Box>
        </Box>

        {!hasUsers && (
          <Alert severity="info" sx={{ mb: 2 }}>
            No accounts exist yet. Create the initial Admin user below.
          </Alert>
        )}

        {error && (
          <Alert severity="error" sx={{ mb: 2 }}>
            {error}
          </Alert>
        )}

        <form onSubmit={handleSubmit}>
          <TextField
            label="Username"
            fullWidth
            margin="normal"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            required
          />
          <TextField
            label="Password"
            type="password"
            fullWidth
            margin="normal"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
            helperText={!hasUsers ? 'Minimum 6 characters' : ''}
          />
          <Button
            type="submit"
            variant="contained"
            fullWidth
            size="large"
            disabled={loading}
            sx={{ mt: 2 }}
          >
            {loading
              ? 'Authenticating...'
              : hasUsers
                ? 'Sign In'
                : 'Create Admin & Sign In'}
          </Button>
        </form>
      </Paper>
    </Box>
  );
}
