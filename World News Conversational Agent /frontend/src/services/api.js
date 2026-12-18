import axios from 'axios';

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000';

let accessTokenGetter = null;

export function configureAuth(getter) {
  accessTokenGetter = typeof getter === 'function' ? getter : null;
}

async function getAuthorizationHeader() {
  if (!accessTokenGetter) return {};

  try {
    const token = await accessTokenGetter();

    if (!token) return {};

    return {
      Authorization: `Bearer ${token}`
    };
  } catch (error) {
    console.error('Unable to get Auth0 access token', error);
    return {};
  }
}

export const api = axios.create({
  baseURL: API_BASE_URL,
  headers: { 'Content-Type': 'application/json' },
  timeout: 60000
});

api.interceptors.request.use(async (config) => {
  const authHeader = await getAuthorizationHeader();

  config.headers = {
    ...(config.headers || {}),
    ...authHeader
  };

  return config;
});

function extractError(error) {
  return (
    error?.response?.data?.detail ||
    error?.response?.data?.message ||
    error?.message ||
    'Request failed'
  );
}

export async function getCurrentUser() {
  try {
    const { data } = await api.get('/me');
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function createConversation() {
  try {
    const { data } = await api.post('/conversations', {});
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function listConversations() {
  try {
    const { data } = await api.get('/conversations');
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function getConversation(conversationId) {
  try {
    const { data } = await api.get(`/conversations/${conversationId}`);
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function patchPreferences(preferences, conversationId) {
  try {
    const { data } = await api.patch(
      `/conversations/${conversationId}/preferences`,
      preferences
    );
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function updateConversationPreferences(conversationId, preferences) {
  return patchPreferences(preferences, conversationId);
}

export async function sendConversationMessage(conversationId, message) {
  try {
    const { data } = await api.post(`/conversations/${conversationId}/chat`, { message });
    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

function dispatchSseFrame(rawFrame, handlers) {
  let eventType = 'message';
  let dataLine = '';

  for (const line of rawFrame.split('\n')) {
    if (line.startsWith('event:')) {
      eventType = line.slice('event:'.length).trim();
    } else if (line.startsWith('data:')) {
      dataLine += line.slice('data:'.length).trim();
    }
  }

  if (!dataLine) return;

  let data;
  try {
    data = JSON.parse(dataLine);
  } catch (error) {
    console.error('Failed to parse streaming response chunk', error, rawFrame);
    return;
  }

  switch (eventType) {
    case 'meta':
      handlers.onMeta?.(data);
      break;
    case 'chunk':
      handlers.onChunk?.(data.text || '');
      break;
    case 'replace':
      handlers.onReplace?.(data.text || '');
      break;
    case 'done':
      handlers.onDone?.(data);
      break;
    case 'saved':
      handlers.onSaved?.(data.messages || []);
      break;
    case 'error':
      handlers.onError?.(data.message || 'Something went wrong.');
      break;
    default:
      break;
  }
}

export async function streamConversationMessage(conversationId, message, handlers = {}) {
  let response;

  const authHeader = await getAuthorizationHeader();

  try {
    response = await fetch(`${API_BASE_URL}/conversations/${conversationId}/chat/stream`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...authHeader
      },
      body: JSON.stringify({ message })
    });
  } catch (error) {
    throw new Error(error?.message || 'Request failed');
  }

  if (!response.ok || !response.body) {
    let detail = '';
    try {
      const text = await response.text();
      detail = JSON.parse(text)?.detail || text;
    } catch (error) {
      // response body was not JSON/text we could use
    }
    throw new Error(detail || `Request failed with status ${response.status}`);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();

    if (done) break;

    buffer += decoder.decode(value, { stream: true });

    let boundary = buffer.indexOf('\n\n');

    while (boundary !== -1) {
      const rawFrame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);

      dispatchSseFrame(rawFrame, handlers);

      boundary = buffer.indexOf('\n\n');
    }
  }

  if (buffer.trim()) {
    dispatchSseFrame(buffer, handlers);
  }
}

export async function globeClick(conversationId, country) {
  try {
    const { data } = await api.post(`/conversations/${conversationId}/globe-click`, {
      country: country.name,
      country_code: country.code,
      lat: country.clickedLat ?? country.lat,
      lng: country.clickedLng ?? country.lng
    });

    return data;
  } catch (error) {
    throw new Error(extractError(error));
  }
}

export async function deleteConversation(conversationId) {
  try {
    await api.delete(`/conversations/${conversationId}`);
  } catch (error) {
    throw new Error(extractError(error));
  }
}
