import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import vm from 'node:vm';

const source = await readFile(new URL('../assets/site.js', import.meta.url), 'utf8');

class FakeElement {
  constructor(tagName, elements) {
    this.tagName = tagName;
    this.children = [];
    this.dataset = {};
    this.hidden = false;
    this.listeners = {};
    elements.push(this);
  }

  addEventListener(type, listener) {
    this.listeners[type] = listener;
  }

  append(...children) {
    this.children.push(...children);
  }

  focus() {}

  querySelector() {
    return null;
  }

  setAttribute(name, value) {
    this[name] = value;
  }

  toggleAttribute(name, value) {
    this[name] = value;
  }
}

const runPage = ({ consent, search = '', hash = '', lang = 'tr', preferences = false } = {}) => {
  const elements = [];
  const footer = new FakeElement('div', elements);
  if (preferences) {
    for (const id of ['analytics-preferences', 'analytics-status', 'analytics-accept', 'analytics-reject']) {
      const element = new FakeElement(id.includes('accept') || id.includes('reject') ? 'button' : 'div', elements);
      element.id = id;
    }
  }
  const appendedScripts = [];
  const cookieWrites = [];
  const storage = new Map();
  if (consent) storage.set('cc_analytics_consent_v1', consent);

  const document = {
    documentElement: { lang },
    head: {
      append(element) {
        if (element.tagName === 'script') appendedScripts.push(element);
      },
    },
    title: 'Test sayfası',
    createElement(tagName) {
      return new FakeElement(tagName, elements);
    },
    getElementById(id) {
      return elements.find((element) => element.id === id) || null;
    },
    querySelectorAll(selector) {
      return selector === '.footer-links' ? [footer] : [];
    },
  };
  Object.defineProperty(document, 'cookie', {
    get: () => '_ga=test; _ga_TEST=test',
    set: (value) => cookieWrites.push(value),
  });

  const window = {
    localStorage: {
      getItem: (key) => storage.get(key) ?? null,
      setItem: (key, value) => storage.set(key, value),
    },
    location: {
      hash,
      hostname: 'cagricakir.com.tr',
      origin: 'https://cagricakir.com.tr',
      pathname: preferences ? (lang === 'en' ? '/privacy.html' : '/gizlilik.html') : '/index.html',
      search,
    },
    matchMedia: () => ({ addEventListener() {}, matches: false }),
  };

  vm.runInNewContext(source, { Date, document, encodeURIComponent, window });
  return {
    appendedScripts,
    get calls() {
      return (window.dataLayer || []).map((args) => Array.from(args));
    },
    cookieWrites,
    elements,
    footer,
    storage,
    window,
  };
};

const finishGoogleLoad = (result) => {
  assert.equal(result.appendedScripts.length, 1);
  result.appendedScripts[0].listeners.load();
};

test('does not load Google before explicit acceptance', () => {
  const result = runPage();

  assert.equal(result.appendedScripts.length, 0);
  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], true);
  assert.deepEqual(result.calls[0].slice(0, 2), ['consent', 'default']);
  assert.equal(result.calls[0][2].analytics_storage, 'denied');
  assert.equal(result.calls[0][2].ad_storage, 'denied');
});

test('sends one sanitised page_view with advertising signals disabled', () => {
  const result = runPage({ consent: 'granted' });
  const config = result.calls.find((call) => call[0] === 'config');

  assert.equal(result.appendedScripts.length, 1);
  assert.equal(result.appendedScripts[0].src, 'https://www.googletagmanager.com/gtag/js?id=G-W92EZDY9L4');
  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], false);
  assert.equal(config[2].send_page_view, false);
  assert.equal(config[2].allow_google_signals, false);
  assert.equal(config[2].allow_ad_personalization_signals, false);
  assert.equal(result.calls.some((call) => call[0] === 'event' && call[1] === 'page_view'), false);

  finishGoogleLoad(result);
  const pageView = result.calls.find((call) => call[0] === 'event' && call[1] === 'page_view');
  assert.deepEqual(JSON.parse(JSON.stringify(pageView[2])), {
    page_location: 'https://cagricakir.com.tr/index.html',
    page_path: '/index.html',
    page_title: 'Test sayfası',
    page_referrer: '',
  });
});

test('excludes URLs carrying query or hash data', () => {
  for (const location of [{ search: '?email=test@example.com' }, { hash: '#private-fragment' }]) {
    const result = runPage({ consent: 'granted', ...location });
    assert.equal(result.appendedScripts.length, 0);
    assert.equal(result.calls.length, 0);
  }
});

test('withdrawal denies consent and clears accessible analytics cookies', () => {
  const result = runPage({ consent: 'granted', preferences: true });
  const reject = result.elements.find((element) => element.id === 'analytics-reject');

  finishGoogleLoad(result);
  reject.listeners.click();

  assert.equal(result.storage.get('cc_analytics_consent_v1'), 'denied');
  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], true);
  assert.ok(result.cookieWrites.some((value) => value.startsWith('_ga=') && value.includes('Max-Age=0')));
  assert.ok(result.cookieWrites.some((value) => value.startsWith('_ga_TEST=') && value.includes('Max-Age=0')));
  const lastConsentUpdate = result.calls.filter((call) => call[0] === 'consent' && call[1] === 'update').at(-1);
  assert.equal(lastConsentUpdate[2].analytics_storage, 'denied');
  assert.equal(lastConsentUpdate[2].ad_storage, 'denied');
  assert.equal(result.calls.filter((call) => call[0] === 'event' && call[1] === 'page_view').length, 1);
});

test('withdrawal while Google is loading cancels the queued page view and delayed collection', () => {
  const result = runPage({ consent: 'granted', preferences: true });
  const reject = result.elements.find((element) => element.id === 'analytics-reject');

  reject.listeners.click();
  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], true);

  finishGoogleLoad(result);
  assert.equal(result.calls.filter((call) => call[0] === 'event' && call[1] === 'page_view').length, 0);
  const delayedCollections = result.window['ga-disable-G-W92EZDY9L4'] ? 0 : 1;
  assert.equal(delayedCollections, 0);
});

test('renewed acceptance re-enables collection and sends one fresh page view', () => {
  const result = runPage({ consent: 'granted', preferences: true });
  const reject = result.elements.find((element) => element.id === 'analytics-reject');
  const accept = result.elements.find((element) => element.id === 'analytics-accept');

  finishGoogleLoad(result);
  reject.listeners.click();
  accept.listeners.click();

  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], false);
  assert.equal(result.appendedScripts.length, 1);
  assert.equal(result.calls.filter((call) => call[0] === 'event' && call[1] === 'page_view').length, 2);
});

test('reject and re-accept during loading emits only the latest accepted page view', () => {
  const result = runPage({ consent: 'granted', preferences: true });
  const reject = result.elements.find((element) => element.id === 'analytics-reject');
  const accept = result.elements.find((element) => element.id === 'analytics-accept');

  reject.listeners.click();
  accept.listeners.click();
  finishGoogleLoad(result);

  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], false);
  assert.equal(result.calls.filter((call) => call[0] === 'event' && call[1] === 'page_view').length, 1);
});

test('public pages offer a privacy footer link without any dialog or buttons', () => {
  for (const [lang, href] of [['tr', 'gizlilik.html'], ['en', 'privacy.html']]) {
    for (const consent of [undefined, 'granted', 'denied']) {
      const result = runPage({ lang, consent });
      assert.equal(result.footer.children[0].href, href);
      assert.equal(result.elements.some((element) => ['section', 'button'].includes(element.tagName)), false);
      assert.equal(result.appendedScripts.length, consent === 'granted' ? 1 : 0);
    }
  }
});

test('privacy pages start off and only load Google after an explicit click', () => {
  for (const [lang, off, on] of [['tr', 'Analiz kapalı.', 'Analiz açık.'], ['en', 'Analytics is off.', 'Analytics is on.']]) {
    const result = runPage({ lang, preferences: true });
    const status = result.elements.find((element) => element.id === 'analytics-status');
    assert.equal(result.appendedScripts.length, 0);
    assert.equal(status.textContent, off);
    result.elements.find((element) => element.id === 'analytics-accept').listeners.click();
    assert.equal(result.storage.get('cc_analytics_consent_v1'), 'granted');
    assert.equal(status.textContent, on);
    finishGoogleLoad(result);
    assert.equal(result.calls.filter((call) => call[0] === 'event' && call[1] === 'page_view').length, 1);
  }
});

test('privacy choices work with a query or fragment without loading Google', () => {
  const result = runPage({ preferences: true, search: '?private', hash: '#main' });
  result.elements.find((element) => element.id === 'analytics-accept').listeners.click();
  assert.equal(result.storage.get('cc_analytics_consent_v1'), 'granted');
  assert.equal(result.window['ga-disable-G-W92EZDY9L4'], true);
  assert.equal(result.appendedScripts.length, 0);
  result.elements.find((element) => element.id === 'analytics-reject').listeners.click();
  assert.equal(result.storage.get('cc_analytics_consent_v1'), 'denied');
  assert.ok(result.cookieWrites.some((value) => value.startsWith('_ga=')));
});
