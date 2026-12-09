import React, { useEffect, useState } from 'react';
import {
  Alert,
  Box,
  Button,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableRow,
  Typography,
} from '@mui/material';
import { api, apiErrorMessage } from '../api/client';

export default function AuditLogsPage() {
  const [logs, setLogs] = useState([]);
  const [error, setError] = useState('');

  const load = async () => {
    setError('');
    try {
      const { data } = await api.get('/audit-logs?limit=200');
      setLogs(data || []);
    } catch (err) {
      setError(apiErrorMessage(err, 'Failed to load audit logs.'));
    }
  };

  useEffect(() => { load(); }, []);

  return (
    <Box>
      <Typography variant="h5" gutterBottom>Audit Logs</Typography>
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>
        Administrator-only view of authentication and operational actions recorded by the backend.
      </Typography>
      {error && <Alert severity="error" sx={{ mb: 2 }}>{error}</Alert>}
      <Box sx={{ mb: 1.5 }}>
        <Button size="small" variant="outlined" onClick={load}>Refresh</Button>
      </Box>
      <Paper sx={{ p: 2 }}>
        {logs.length === 0 ? (
          <Typography color="text.secondary">No audit entries recorded.</Typography>
        ) : (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Time</TableCell><TableCell>User</TableCell><TableCell>Role</TableCell>
                <TableCell>Action</TableCell><TableCell>Target</TableCell><TableCell>Detail</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {logs.map((l) => (
                <TableRow key={l.id}>
                  <TableCell>{l.created_at}</TableCell>
                  <TableCell>{l.username}</TableCell>
                  <TableCell>{l.role}</TableCell>
                  <TableCell>{l.action}</TableCell>
                  <TableCell>{l.target || '—'}</TableCell>
                  <TableCell>{l.detail || '—'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Paper>
    </Box>
  );
}
