import { api } from './api.js';

const form = document.getElementById('login-form');
const err = document.getElementById('login-error');
form.addEventListener('submit', async (e) => {
  e.preventDefault();
  err.textContent = '';
  const btn = form.querySelector('button');
  btn.disabled = true;
  try {
    await api.post('/api/auth/login', { username: form.username.value.trim(), password: form.password.value });
    window.location.href = '/';
  } catch (ex) {
    err.textContent = ex.message || 'Sign-in failed.';
    form.password.value = '';
    form.password.focus();
  } finally {
    btn.disabled = false;
  }
});
