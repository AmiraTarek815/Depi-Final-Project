/**
 * SERS — Login page logic.
 * - Validates existing token before redirecting (no redirect loop on expiry).
 * - Dark mode form handling.
 */

const DEMOS = {
  doctor:  { email: 'doctor@sers.uk',  password: 'doctor123'  },
  officer: { email: 'officer@sers.uk', password: 'officer123' },
  admin:   { email: 'admin@sers.uk',   password: 'admin123'   },
};

function fillDemo(role) {
  document.getElementById('email').value    = DEMOS[role].email;
  document.getElementById('password').value = DEMOS[role].password;
}

// Validate existing token before auto-redirect (prevents redirect loops)
(async () => {
  if (!Auth.isLoggedIn()) return;
  try {
    const me = await API.me();
    redirectByRole(me.role);
  } catch {
    // Token is invalid/expired — clear silently and stay on login page
    Auth.clear();
  }
})();

// Form submit
document.getElementById('login-form').addEventListener('submit', async (e) => {
  e.preventDefault();
  const btn   = document.getElementById('sign-in-btn');
  const errEl = document.getElementById('error-msg');
  errEl.classList.add('hidden');

  btn.disabled = true;
  btn.innerHTML = `<span class="spinner"></span> Signing in…`;

  try {
    const res = await API.login({
      email:    document.getElementById('email').value.trim(),
      password: document.getElementById('password').value,
    });
    Auth.save(res.access_token, res.role, res.full_name, res.hospital_id);
    showToast(`Welcome, ${res.full_name}!`, 'success');
    setTimeout(() => redirectByRole(res.role), 500);
  } catch (err) {
    errEl.textContent   = err.message || 'Invalid credentials. Please try again.';
    errEl.classList.remove('hidden');
    btn.disabled = false;
    btn.innerHTML = `
      <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
        <path d="M15 3h4a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2h-4"/>
        <polyline points="10 17 15 12 10 7"/><line x1="15" y1="12" x2="3" y2="12"/>
      </svg>
      Sign In`;
  }
});
