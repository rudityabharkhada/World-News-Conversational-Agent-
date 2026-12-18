import { useEffect, useMemo, useRef, useState } from 'react';
import { useAuth0 } from '@auth0/auth0-react';
import Globe from 'react-globe.gl';
import {
  CalendarDays,
  ExternalLink,
  Globe2,
  Link2,
  Loader2,
  LogIn,
  LogOut,
  MapPin,
  MessageCircle,
  Newspaper,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
  UserRound
} from 'lucide-react';

import {
  COUNTRIES,
  COUNTRY_MARKERS,
  LIMITS,
  SUMMARY_STYLES,
  TOPICS,
  findNearestCountry
} from './data/countries';

import {
  configureAuth,
  createConversation,
  deleteConversation,
  getConversation,
  listConversations,
  patchPreferences,
  streamConversationMessage
} from './services/api';

import './styles.css';


function cleanUrl(url = '') {
  return String(url).replace(/[),.]+$/g, '').trim();
}


function renderInline(text = '') {
  const urlRegex = /(https?:\/\/[^\s]+)/g;
  const parts = String(text).split(urlRegex);

  return parts.map((part, index) => {
    if (urlRegex.test(part)) {
      const url = cleanUrl(part);

      return (
        <a
          className="inline-rich-link"
          href={url}
          target="_blank"
          rel="noreferrer"
          key={`${url}-${index}`}
        >
          <Link2 size={14} />
          Open link
        </a>
      );
    }

    const boldParts = part.split(/(\*\*[^*]+\*\*)/g);

    return boldParts.map((boldPart, boldIndex) => {
      if (boldPart.startsWith('**') && boldPart.endsWith('**')) {
        return (
          <strong key={`${index}-${boldIndex}`} className="rich-bold">
            {boldPart.slice(2, -2)}
          </strong>
        );
      }

      return <span key={`${index}-${boldIndex}`}>{boldPart}</span>;
    });
  });
}


function parseNewsItemsFromText(content = '') {
  const lines = String(content)
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);

  const intro = [];
  const items = [];
  let current = null;

  for (const line of lines) {
    const itemMatch = line.match(/^(\d+)\.\s+(.*)$/);

    if (itemMatch) {
      if (current) items.push(current);

      current = {
        index: Number(itemMatch[1]),
        titleLine: itemMatch[2],
        rawLines: [itemMatch[2]]
      };
    } else if (current) {
      current.rawLines.push(line);
    } else {
      intro.push(line);
    }
  }

  if (current) items.push(current);

  const parsedItems = items.map((item) => {
    const rawText = item.rawLines.join('\n');

    let title = item.titleLine;
    let source = '';
    let published = '';
    let description = '';
    let url = '';

    const urlLine = item.rawLines.find((line) => /^URL:/i.test(line));
    if (urlLine) {
      url = cleanUrl(urlLine.replace(/^URL:\s*/i, ''));
    } else {
      const urlMatch = rawText.match(/https?:\/\/[^\s]+/);
      if (urlMatch) url = cleanUrl(urlMatch[0]);
    }

    const sourceLine = item.rawLines.find((line) => /^Source:/i.test(line));
    if (sourceLine) {
      source = sourceLine.replace(/^Source:\s*/i, '').trim();
    }

    const publishedLine = item.rawLines.find((line) => /^Published:/i.test(line));
    if (publishedLine) {
      published = publishedLine.replace(/^Published:\s*/i, '').trim();
    }

    const descriptionLine = item.rawLines.find((line) => /^Description:/i.test(line));
    if (descriptionLine) {
      description = descriptionLine.replace(/^Description:\s*/i, '').trim();
    }

    if (title.includes(' | Published:')) {
      const [left, right] = title.split(' | Published:');
      title = left.trim();
      published = published || right.trim();
    }

    if (title.includes(' — ')) {
      const pieces = title.split(' — ');
      title = pieces[0].trim();

      const sourcePart = pieces.slice(1).join(' — ').trim();

      if (sourcePart.includes(' | Published:')) {
        const [sourceOnly, publishedOnly] = sourcePart.split(' | Published:');
        source = source || sourceOnly.trim();
        published = published || publishedOnly.trim();
      } else {
        source = source || sourcePart;
      }
    }

    if (!description) {
      const ignoredPrefixes = [/^URL:/i, /^Source:/i, /^Published:/i];
      const possibleDescription = item.rawLines
        .slice(1)
        .filter((line) => !ignoredPrefixes.some((regex) => regex.test(line)))
        .join(' ')
        .trim();

      description = possibleDescription;
    }

    return {
      index: item.index,
      title,
      source,
      published,
      description,
      url
    };
  });

  return {
    intro: intro.join(' '),
    items: parsedItems.filter((item) => item.title)
  };
}


function RichText({ content }) {
  const lines = String(content || '').split(/\r?\n/);
  const blocks = [];
  let bulletBuffer = [];

  function flushBullets() {
    if (bulletBuffer.length) {
      blocks.push({
        type: 'bullets',
        items: bulletBuffer
      });
      bulletBuffer = [];
    }
  }

  lines.forEach((line, index) => {
    const trimmed = line.trim();

    if (!trimmed) {
      flushBullets();
      return;
    }

    if (/^[-*]\s+/.test(trimmed)) {
      bulletBuffer.push(trimmed.replace(/^[-*]\s+/, ''));
      return;
    }

    flushBullets();

    if (/^#{1,4}\s+/.test(trimmed)) {
      blocks.push({
        type: 'heading',
        text: trimmed.replace(/^#{1,4}\s+/, '')
      });
      return;
    }

    if (/^\d+\.\s+/.test(trimmed)) {
      blocks.push({
        type: 'numbered',
        text: trimmed
      });
      return;
    }

    blocks.push({
      type: 'paragraph',
      text: trimmed,
      key: index
    });
  });

  flushBullets();

  return (
    <div className="rich-text">
      {blocks.map((block, index) => {
        if (block.type === 'heading') {
          return <h3 key={index}>{renderInline(block.text)}</h3>;
        }

        if (block.type === 'bullets') {
          return (
            <ul key={index} className="rich-bullet-list">
              {block.items.map((item, itemIndex) => (
                <li key={itemIndex}>{renderInline(item)}</li>
              ))}
            </ul>
          );
        }

        if (block.type === 'numbered') {
          return (
            <p key={index} className="rich-numbered-line">
              {renderInline(block.text)}
            </p>
          );
        }

        return <p key={index}>{renderInline(block.text)}</p>;
      })}
    </div>
  );
}


function PremiumNewsResponse({ content }) {
  const parsed = parseNewsItemsFromText(content);

  if (parsed.items.length < 2) {
    return <RichText content={content} />;
  }

  return (
    <div className="premium-news-response">
      <div className="response-kicker">
        <Sparkles size={16} />
        AI-curated news brief
      </div>

      {parsed.intro && (
        <div className="news-response-intro">
          {renderInline(parsed.intro)}
        </div>
      )}

      <div className="premium-news-list">
        {parsed.items.map((item) => (
          <article className="premium-news-item" key={`${item.index}-${item.title}`}>
            <div className="premium-news-rank">{item.index}</div>

            <div className="premium-news-body">
              <h3>{renderInline(item.title)}</h3>

              <div className="news-meta-row">
                {item.source && (
                  <span className="news-meta-pill">
                    <Newspaper size={14} />
                    {item.source}
                  </span>
                )}

                {item.published && (
                  <span className="news-meta-pill">
                    <CalendarDays size={14} />
                    {item.published}
                  </span>
                )}
              </div>

              {item.description && (
                <p className="premium-news-description">
                  {renderInline(item.description)}
                </p>
              )}

              {item.url && (
                <a
                  className="premium-news-link"
                  href={item.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  Read full article
                  <ExternalLink size={15} />
                </a>
              )}
            </div>
          </article>
        ))}
      </div>
    </div>
  );
}


function MessageContent({ message }) {
  const content = message?.content || '';

  if (message?.role === 'assistant') {
    return (
      <div className="assistant-rich-answer">
        <PremiumNewsResponse content={content} />
        {message.streaming && <span className="streaming-cursor" />}
      </div>
    );
  }

  return (
    <div className="user-rich-answer">
      <RichText content={content} />
      {message.streaming && <span className="streaming-cursor" />}
    </div>
  );
}


function NewsCards({ articles }) {
  if (!articles?.length) return null;

  return (
    <div className="news-cards">
      {articles.slice(0, 10).map((article, index) => {
        const link = article.link || article.url || '#';

        return (
          <a
            className="news-card"
            href={link}
            target="_blank"
            rel="noreferrer"
            key={`${article.title || 'article'}-${index}`}
          >
            <div className="news-card-image">
              {article.image_url ? (
                <img src={article.image_url} alt="news" />
              ) : (
                <Newspaper size={30} />
              )}
            </div>

            <div className="news-card-body">
              <div className="news-card-meta">
                <span>{article.source_name || article.source || 'Unknown source'}</span>
                {article.pubDate && <span>{article.pubDate}</span>}
              </div>

              <strong>{article.title || 'Untitled headline'}</strong>

              <p>{article.description || 'Open article for details.'}</p>

              {link !== '#' && (
                <em>
                  Open article
                  <ExternalLink size={13} />
                </em>
              )}
            </div>
          </a>
        );
      })}
    </div>
  );
}


function CenterConversation({
  messages,
  articles,
  input,
  setInput,
  onSend,
  loading,
  status
}) {
  return (
    <div className="center-chat-panel">
      <div className="center-chat-header">
        <div>
          <h2>Conversation</h2>
          <p>Ask for news, summaries, simplification, or a daily digest.</p>
        </div>
      </div>

      <div className="center-chat-messages">
        {!messages?.length && !articles?.length && (
          <div className="empty-chat-state">
            <div className="empty-orb">
              <Sparkles size={28} />
            </div>
            <h3>Start your intelligence briefing</h3>
            <p>
              Try “Give top 5 world news”, “Summarize article 2”,
              or “Explain the India economy news in simple words”.
            </p>
          </div>
        )}

        {messages?.map((message, index) => (
          <div
            className={`message-row ${message.role === 'user' ? 'user' : 'assistant'}`}
            key={message.message_id || message._localId || `${message.role}-${index}`}
          >
            <div className="message-avatar">
              {message.role === 'user' ? <UserRound size={17} /> : <Sparkles size={17} />}
            </div>

            <div className="message-bubble">
              <span className="message-author">
                {message.role === 'user' ? 'You' : 'News Agent'}
              </span>

              <MessageContent message={message} />
            </div>
          </div>
        ))}

        <NewsCards articles={articles} />
      </div>

      <div className="center-chat-input">
        <span>{status || 'Ready.'}</span>

        <div className="input-row">
          <input
            value={input}
            onChange={(event) => setInput(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === 'Enter') {
                onSend();
              }
            }}
            placeholder="Ask for news, summaries, simplification or digest..."
          />

          <button onClick={onSend} disabled={loading || !input.trim()}>
            <Send size={18} />
          </button>
        </div>
      </div>
    </div>
  );
}


function Sidebar({
  conversations,
  activeConversationId,
  onNewChat,
  onOpenConversation,
  onDeleteConversation,
  auth
}) {
  return (
    <aside className="sidebar">
      <div className="brand">
        <Globe2 size={24} />
        <div>
          <h1>World News Agent</h1>
          <p>Globe-powered AI news</p>
        </div>
      </div>

      <div className="auth-user-card">
        <div className="auth-user-main">
          <UserRound size={18} />
          <div>
            <strong>{auth?.username || 'Local User'}</strong>
            <span>{auth?.role || 'User'}{auth?.disabled ? ' • Dev mode' : ''}</span>
          </div>
        </div>

        {auth?.logout && (
          <button className="auth-small-btn" onClick={auth.logout} title="Logout">
            <LogOut size={15} />
            Logout
          </button>
        )}
      </div>

      <button className="new-chat-btn" onClick={onNewChat}>
        <Plus size={18} />
        New Chat
      </button>

      <div className="history-title">Chat History</div>

      <div className="conversation-list">
        {!conversations.length && (
          <p className="empty-history">No conversations yet.</p>
        )}

        {conversations.map((conversation) => (
          <button
            key={conversation.conversation_id}
            className={`conversation-item ${
              activeConversationId === conversation.conversation_id ? 'active' : ''
            }`}
            onClick={() => onOpenConversation(conversation.conversation_id)}
          >
            <MessageCircle size={17} />

            <span>{conversation.title || 'New chat'}</span>

            <Trash2
              size={15}
              className="delete-icon"
              onClick={(event) => {
                event.stopPropagation();
                onDeleteConversation(conversation.conversation_id);
              }}
            />
          </button>
        ))}
      </div>
    </aside>
  );
}


function PreferencesPanel({
  preferences,
  selectedCountry,
  onPreferenceChange,
  onChangeCountry,
  onFetchNews,
  loading
}) {
  const selectedTopics = preferences.topics || [];

  function toggleTopic(topic) {
    // V4: treat domain/topic as a single hard filter. Multiple selected domains
    // made the backend choose the first one and caused confusing results.
    const updatedTopics = selectedTopics.includes(topic) ? [] : [topic];

    onPreferenceChange({ topics: updatedTopics });
  }

  return (
    <aside className="right-panel">
      <section className="panel-card">
        <h2>Preferences</h2>

        <label>Topics</label>
        <div className="topic-list">
          {TOPICS.map((topic) => (
            <button
              key={topic}
              className={`chip ${selectedTopics.includes(topic) ? 'selected' : ''}`}
              onClick={() => toggleTopic(topic)}
            >
              {topic}
            </button>
          ))}
        </div>

        <label>Summary</label>
        <select
          value={preferences.summary_style || 'Simple'}
          onChange={(event) =>
            onPreferenceChange({ summary_style: event.target.value })
          }
        >
          {SUMMARY_STYLES.map((style) => (
            <option key={style} value={style}>
              {style}
            </option>
          ))}
        </select>

        <label>Articles</label>
        <select
          value={preferences.limit || 5}
          onChange={(event) =>
            onPreferenceChange({ limit: Number(event.target.value) })
          }
        >
          {LIMITS.map((limit) => (
            <option key={limit} value={limit}>
              {limit}
            </option>
          ))}
        </select>

        <div className="selected-country-box">
          <span>Selected country</span>
          <strong>{selectedCountry?.name || preferences.country || 'World'}</strong>
        </div>

        <button
          className="fetch-preferences-btn"
          onClick={onFetchNews}
          disabled={loading}
        >
          {loading ? (
            <>
              <Loader2 size={17} className="spin" />
              Fetching...
            </>
          ) : (
            <>
              <Newspaper size={17} />
              Fetch News
            </>
          )}
        </button>

        <p className="fetch-helper-text">
          Uses selected country, topic/domain, summary style and article count.
        </p>

        <button className="change-country-btn" onClick={onChangeCountry}>
          Change country on globe
        </button>
      </section>
    </aside>
  );
}


function NewsGlobe({ selectedCountry, onCountryClick, loading }) {
  const globeRef = useRef(null);
  const wrapRef = useRef(null);

  const [dimensions, setDimensions] = useState({
    width: 900,
    height: 700
  });

  const points = useMemo(() => COUNTRY_MARKERS, []);

  useEffect(() => {
    if (!wrapRef.current) return;

    function updateSize() {
      if (!wrapRef.current) return;

      const rect = wrapRef.current.getBoundingClientRect();

      setDimensions({
        width: Math.max(360, Math.floor(rect.width)),
        height: Math.max(420, Math.floor(rect.height))
      });
    }

    updateSize();

    const observer = new ResizeObserver(updateSize);
    observer.observe(wrapRef.current);

    window.addEventListener('resize', updateSize);

    return () => {
      observer.disconnect();
      window.removeEventListener('resize', updateSize);
    };
  }, []);

  useEffect(() => {
    if (!globeRef.current) return;

    const controls = globeRef.current.controls();
    controls.autoRotate = true;
    controls.autoRotateSpeed = 0.28;
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;

    globeRef.current.pointOfView(
      {
        lat: 20,
        lng: 78,
        altitude: 1.75
      },
      0
    );
  }, []);

  useEffect(() => {
    if (selectedCountry?.code && globeRef.current) {
      globeRef.current.controls().autoRotate = false;

      globeRef.current.pointOfView(
        {
          lat: selectedCountry.lat,
          lng: selectedCountry.lng,
          altitude: 1.45
        },
        900
      );
    }
  }, [selectedCountry]);

  function handleRawGlobeClick(coords) {
    if (!coords || loading) return;

    const nearestCountry = findNearestCountry(coords.lat, coords.lng);

    onCountryClick({
      ...nearestCountry,
      approximate: true
    });
  }

  function createPinElement(country) {
    const element = document.createElement('button');
    element.className = `globe-location-pin ${
      selectedCountry?.code === country.code ? 'active' : ''
    }`;
    element.type = 'button';
    element.title = `Select ${country.name}`;
    element.innerHTML = `
      <span class="pin-ring"></span>
      <span class="pin-dot"></span>
      <span class="pin-label">${country.name}</span>
    `;

    element.onclick = (event) => {
      event.stopPropagation();
      if (!loading) onCountryClick(country);
    };

    return element;
  }

  return (
    <div className="globe-panel">
      <div className="globe-header">
        <div>
          <h2>Click anywhere on the globe to select country</h2>
          <p>
            The app detects the nearest supported country. Then choose topic/count and click Fetch News.
          </p>
        </div>

        {loading && (
          <span className="loading-pill">
            <Loader2 size={16} className="spin" />
            Fetching...
          </span>
        )}
      </div>

      <div className="globe-canvas-wrap" ref={wrapRef}>
        <Globe
          ref={globeRef}
          width={dimensions.width}
          height={dimensions.height}
          backgroundColor="rgba(0,0,0,0)"
          globeImageUrl="//unpkg.com/three-globe/example/img/earth-night.jpg"
          bumpImageUrl="//unpkg.com/three-globe/example/img/earth-topology.png"
          showAtmosphere
          atmosphereColor="#80d8ff"
          atmosphereAltitude={0.22}
          enablePointerInteraction
          onGlobeClick={handleRawGlobeClick}

          htmlElementsData={points}
          htmlLat="lat"
          htmlLng="lng"
          htmlAltitude={0.06}
          htmlElement={createPinElement}

          labelsData={points}
          labelLat="lat"
          labelLng="lng"
          labelText={(country) => country.name}
          labelSize={(country) =>
            selectedCountry?.code === country.code ? 0.78 : 0.58
          }
          labelAltitude={0.085}
          labelDotRadius={0}
          labelColor={(country) =>
            selectedCountry?.code === country.code
              ? 'rgba(255,255,255,1)'
              : 'rgba(224,242,254,0.92)'
          }
          labelResolution={2}

          pointLabel={(country) => `<b>${country.name}</b><br/>Click to select country`}
        />
      </div>
    </div>
  );
}


function countryFromPreference(preferences) {
  const code = preferences?.country_code || '';

  const matched = COUNTRIES.find((country) => country.code === code);

  if (matched) return matched;

  return COUNTRIES[0];
}


function NewsAgentApp({ auth }) {
  const [conversations, setConversations] = useState([]);
  const [activeConversationId, setActiveConversationId] = useState(null);

  const [messages, setMessages] = useState([]);
  const [articles, setArticles] = useState([]);

  const [preferences, setPreferences] = useState({
    topics: ['Technology'],
    summary_style: 'Simple',
    country: 'World',
    country_code: '',
    limit: 5
  });

  const [selectedCountry, setSelectedCountry] = useState(COUNTRIES[0]);

  const [input, setInput] = useState('');
  const [status, setStatus] = useState('Select a country from the globe to begin.');
  const [loading, setLoading] = useState(false);

  const [globeOpen, setGlobeOpen] = useState(true);
  const [activeView, setActiveView] = useState('globe');

  useEffect(() => {
    if (auth?.apiReady) {
      refreshConversations();
    }
  }, [auth?.apiReady]);

  async function refreshConversations() {
    try {
      const response = await listConversations();
      setConversations(response.conversations || []);
    } catch (error) {
      console.error(error);
      setStatus('Backend is not reachable. Start FastAPI on port 8000.');
    }
  }

  async function handleNewChat() {
    setLoading(true);
    setStatus('Creating new conversation...');

    try {
      const conversation = await createConversation();

      setActiveConversationId(conversation.conversation_id);
      setMessages([]);
      setArticles([]);

      const loadedPreferences = conversation.preferences || preferences;
      setPreferences(loadedPreferences);

      const country = countryFromPreference(loadedPreferences);
      setSelectedCountry(country);

      setGlobeOpen(true);
      setActiveView('globe');

      await refreshConversations();

      setStatus('New chat created. Select a country on the globe.');
      return conversation.conversation_id;
    } catch (error) {
      console.error(error);
      setStatus('Could not create new chat. Check backend terminal logs.');
      return null;
    } finally {
      setLoading(false);
    }
  }

  async function handleOpenConversation(conversationId) {
    setLoading(true);
    setStatus('Opening previous conversation...');

    try {
      const conversation = await getConversation(conversationId);

      setActiveConversationId(conversation.conversation_id);
      setMessages(conversation.messages || []);
      setArticles([]);

      const loadedPreferences = conversation.preferences || preferences;
      setPreferences(loadedPreferences);

      const country = countryFromPreference(loadedPreferences);
      setSelectedCountry(country);

      setGlobeOpen(false);
      setActiveView('chat');

      setStatus('Previous conversation loaded.');
    } catch (error) {
      console.error(error);
      setStatus('Could not open conversation. Check backend logs.');
    } finally {
      setLoading(false);
    }
  }

  async function handleDeleteConversation(conversationId) {
    try {
      await deleteConversation(conversationId);

      if (activeConversationId === conversationId) {
        setActiveConversationId(null);
        setMessages([]);
        setArticles([]);
        setGlobeOpen(true);
        setActiveView('globe');
      }

      await refreshConversations();
      setStatus('Conversation deleted.');
    } catch (error) {
      console.error(error);
      setStatus('Could not delete conversation.');
    }
  }

  async function handlePreferenceChange(updates) {
    const nextPreferences = {
      ...preferences,
      ...updates
    };

    setPreferences(nextPreferences);

    if (!activeConversationId) return;

    try {
      await patchPreferences(updates, activeConversationId);
      await refreshConversations();
      setStatus('Preferences updated.');
    } catch (error) {
      console.error(error);
      setStatus('Preference update failed. Check backend logs.');
    }
  }

  async function handleCountryClick(country) {
    let conversationId = activeConversationId;

    if (!conversationId) {
      conversationId = await handleNewChat();
    }

    if (!conversationId) return;

    setSelectedCountry(country);

    const countryText = country.approximate
      ? `${country.name} nearest to clicked location`
      : country.name;

    setStatus(`${countryText} selected. Choose topic/domain and article count, then click Fetch News.`);

    try {
      const preferenceUpdates = {
        country: country.name,
        country_code: country.code
      };

      await patchPreferences(preferenceUpdates, conversationId);

      setPreferences((prev) => ({
        ...prev,
        ...preferenceUpdates
      }));

      await refreshConversations();
    } catch (error) {
      console.error(error);
      setStatus('Country selected locally, but preference save failed. Check backend logs.');
    }
  }

  function buildPreferenceFetchPrompt() {
    const limit = Number(preferences.limit || 5);
    const selectedTopics = preferences.topics || [];
    const topicText = selectedTopics.length
      ? selectedTopics.join(', ')
      : 'top';
    const countryName = selectedCountry?.name || preferences.country || 'World';

    const countryPart = countryName && countryName !== 'World'
      ? `in ${countryName}`
      : 'worldwide';

    return (
      `Fetch ${limit} latest ${topicText} news articles ${countryPart}. ` +
      `Use my selected preferences exactly. Show only relevant articles. ` +
      `If fewer than ${limit} relevant articles are available, say exactly how many relevant articles were found and do not include unrelated articles.`
    );
  }

  async function handleFetchWithPreferences() {
    const prompt = buildPreferenceFetchPrompt();
    await handleSend(prompt);
  }

  async function handleSend(textOverride = null) {
    const text = (textOverride ?? input).trim();

    if (!text) return;

    let conversationId = activeConversationId;

    if (!conversationId) {
      conversationId = await handleNewChat();
    }

    if (!conversationId) return;

    if (textOverride === null) {
      setInput('');
    }
    setLoading(true);
    setStatus('Thinking...');

    const userLocalId = `local-user-${Date.now()}-${Math.random().toString(36).slice(2)}`;
    const assistantLocalId = `local-assistant-${Date.now()}-${Math.random().toString(36).slice(2)}`;

    setMessages((prev) => [
      ...prev,
      { _localId: userLocalId, role: 'user', content: text },
      { _localId: assistantLocalId, role: 'assistant', content: '', streaming: true }
    ]);

    setActiveView('chat');
    setGlobeOpen(false);

    function updateAssistantContent(updater) {
      setMessages((prev) =>
        prev.map((message) =>
          message._localId === assistantLocalId
            ? { ...message, content: updater(message.content) }
            : message
        )
      );
    }

    function finishAssistantContent(updater) {
      setMessages((prev) =>
        prev.map((message) =>
          message._localId === assistantLocalId
            ? { ...message, content: updater(message.content), streaming: false }
            : message
        )
      );
    }

    const intentStatusLabels = {
      fetch_news: 'Fetching premium news brief...',
      summarize: 'Preparing summary...',
      simplify: 'Simplifying the topic...',
      digest: 'Building your digest...',
      chitchat: 'Thinking...'
    };

    let latestArticles = [];
    let reachedTerminalEvent = false;

    try {
      await streamConversationMessage(conversationId, text, {
        onMeta: (data) => {
          setStatus(intentStatusLabels[data.intent] || 'Thinking...');
        },
        onChunk: (chunkText) => {
          updateAssistantContent((current) => current + chunkText);
        },
        onReplace: (replacementText) => {
          updateAssistantContent(() => replacementText);
        },
        onDone: (data) => {
          latestArticles = data.articles || [];
        },
        onSaved: (savedMessages) => {
          reachedTerminalEvent = true;

          setMessages((prev) => {
            const withoutLocal = prev.filter(
              (message) =>
                message._localId !== userLocalId && message._localId !== assistantLocalId
            );

            return [...withoutLocal, ...savedMessages];
          });

          const savedAssistant = savedMessages.find((message) => message.role === 'assistant');

          if (savedAssistant?.intent === 'fetch_news') {
            setArticles(savedAssistant?.metadata?.articles || latestArticles || []);
          } else {
            setArticles([]);
          }
        },
        onError: (errorMessage) => {
          reachedTerminalEvent = true;
          finishAssistantContent(() => `Sorry, I could not respond because: ${errorMessage}`);
          setStatus(errorMessage);
        }
      });

      if (!reachedTerminalEvent) {
        finishAssistantContent(
          (current) => current || 'Sorry, the connection was interrupted before a response arrived.'
        );
        setStatus('Connection interrupted. Please try again.');
      } else {
        setStatus('Response generated.');
      }

      await refreshConversations();
    } catch (error) {
      console.error(error);

      const message = error?.message || 'The assistant could not respond. Please check backend logs.';

      setStatus(message);

      finishAssistantContent(
        (current) => current || `Sorry, I could not respond because: ${message}`
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="app-shell">
      <Sidebar
        conversations={conversations}
        activeConversationId={activeConversationId}
        onNewChat={handleNewChat}
        onOpenConversation={handleOpenConversation}
        onDeleteConversation={handleDeleteConversation}
        auth={auth}
      />

      <main className="workspace">
        {activeView === 'globe' && globeOpen ? (
          <>
            <NewsGlobe
              selectedCountry={selectedCountry}
              onCountryClick={handleCountryClick}
              loading={loading}
            />

            <div className="status-bar">
              {status || 'Select a country from the globe to begin.'}
            </div>
          </>
        ) : (
          <CenterConversation
            messages={messages}
            articles={articles}
            input={input}
            setInput={setInput}
            onSend={handleSend}
            loading={loading}
            status={status}
          />
        )}
      </main>

      <PreferencesPanel
        preferences={preferences}
        selectedCountry={selectedCountry}
        onPreferenceChange={handlePreferenceChange}
        onChangeCountry={() => {
          setGlobeOpen(true);
          setActiveView('globe');
          setStatus('Select a country from the globe.');
        }}
        onFetchNews={handleFetchWithPreferences}
        loading={loading}
      />
    </div>
  );
}


function LoginScreen({ login, error }) {
  return (
    <div className="auth-page">
      <div className="auth-card">
        <div className="auth-logo">
          <Globe2 size={34} />
        </div>
        <h1>World News Agent</h1>
        <p>
          Log in with Auth0 to use the conversational news assistant, save your
          preferences, and continue previous chats securely.
        </p>

        {error && <div className="auth-error">{error}</div>}

        <button className="auth-primary-btn" onClick={login}>
          <LogIn size={18} />
          Log On
        </button>
      </div>
    </div>
  );
}


function AuthLoadingScreen() {
  return (
    <div className="auth-page">
      <div className="auth-card">
        <Loader2 className="spin" size={32} />
        <h1>Checking login...</h1>
        <p>Please wait while Auth0 verifies your session.</p>
      </div>
    </div>
  );
}


function AdminScreen({ user, role, logout }) {
  return (
    <div className="auth-page">
      <div className="auth-card admin-card">
        <div className="auth-logo admin">
          <ShieldCheck size={34} />
        </div>
        <h1>You are logged in as Admin</h1>
        <p>
          Admin accounts are intentionally blocked from the chat window. Use a
          user-role account to access the World News Agent chat.
        </p>
        <div className="auth-profile-box">
          <strong>{user?.name || user?.email || 'Admin'}</strong>
          <span>Role: {role}</span>
        </div>
        <button className="auth-primary-btn" onClick={logout}>
          <LogOut size={18} />
          Logout
        </button>
      </div>
    </div>
  );
}


function LocalDevApp() {
  useEffect(() => {
    configureAuth(null);
  }, []);

  return (
    <NewsAgentApp
      auth={{
        apiReady: true,
        disabled: true,
        username: 'Local Dev User',
        role: 'User'
      }}
    />
  );
}


function AuthenticatedApp() {
  const {
    isLoading,
    isAuthenticated,
    error,
    user,
    loginWithRedirect,
    logout,
    getAccessTokenSilently
  } = useAuth0();

  const audience = import.meta.env.VITE_AUTH0_AUDIENCE || '';
  const rolesClaim = import.meta.env.VITE_AUTH0_ROLES_CLAIM || 'https://stateful-agent.com/roles';
  const [tokenReady, setTokenReady] = useState(false);

  const roles = Array.isArray(user?.[rolesClaim])
    ? user[rolesClaim]
    : user?.[rolesClaim]
      ? [user[rolesClaim]]
      : [];

  const role = roles.some((item) => String(item).toLowerCase() === 'admin')
    ? 'Admin'
    : 'User';

  useEffect(() => {
    if (!isAuthenticated) {
      configureAuth(null);
      setTokenReady(false);
      return;
    }

    configureAuth(async () =>
      getAccessTokenSilently({
        authorizationParams: {
          audience
        }
      })
    );
    setTokenReady(true);
  }, [audience, getAccessTokenSilently, isAuthenticated]);

  const login = () =>
    loginWithRedirect({
      authorizationParams: {
        audience,
        redirect_uri: window.location.origin
      }
    });

  const doLogout = () =>
    logout({
      logoutParams: {
        returnTo: window.location.origin
      }
    });

  if (isLoading) {
    return <AuthLoadingScreen />;
  }

  if (!isAuthenticated) {
    return <LoginScreen login={login} error={error?.message} />;
  }

  if (role === 'Admin') {
    return <AdminScreen user={user} role={role} logout={doLogout} />;
  }

  return (
    <NewsAgentApp
      auth={{
        apiReady: tokenReady,
        username: user?.name || user?.email || 'User',
        email: user?.email,
        role,
        logout: doLogout
      }}
    />
  );
}


export default function App({ authDisabled = false }) {
  if (authDisabled) {
    return <LocalDevApp />;
  }

  return <AuthenticatedApp />;
}