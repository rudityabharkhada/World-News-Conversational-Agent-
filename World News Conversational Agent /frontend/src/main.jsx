import React from 'react';
import { createRoot } from 'react-dom/client';
import { Auth0Provider } from '@auth0/auth0-react';

import App from './App.jsx';
import './styles.css';

const AUTH0_DOMAIN = (import.meta.env.VITE_AUTH0_DOMAIN || '').replace('https://', '').replace('http://', '').replace(/\/$/, '');
const AUTH0_CLIENT_ID = import.meta.env.VITE_AUTH0_CLIENT_ID || '';
const AUTH0_AUDIENCE = import.meta.env.VITE_AUTH0_AUDIENCE || '';

const auth0Enabled = Boolean(AUTH0_DOMAIN && AUTH0_CLIENT_ID && AUTH0_AUDIENCE);

const app = <App authDisabled={!auth0Enabled} />;

createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    {auth0Enabled ? (
      <Auth0Provider
        domain={AUTH0_DOMAIN}
        clientId={AUTH0_CLIENT_ID}
        authorizationParams={{
          redirect_uri: window.location.origin,
          audience: AUTH0_AUDIENCE,
          scope: 'openid profile email'
        }}
        cacheLocation="localstorage"
      >
        {app}
      </Auth0Provider>
    ) : (
      app
    )}
  </React.StrictMode>
);
