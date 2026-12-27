function schoolAddress(address) {
  const url = new URL(address);
  const services = url.searchParams.getAll('service');
  return url.origin === 'https://oauth.zjut.edu.cn' && !url.username && !url.password &&
    url.pathname === '/cas/login' && services.length <= 1 &&
    services.every(service => /^https:\/\/[a-z0-9.-]+\.zjut\.edu\.cn(?:\/.*)?$/i.test(service));
}

function needsVerification() {
  return [...document.querySelectorAll('#authcode, #mobileCode')].some(field => field.checkVisibility());
}

function loginFields() {
  const form = document.querySelector('form#fm1');
  const user = form?.querySelector('input#username[type=text]');
  const password = form?.querySelector('input#ppassword[type=password]');
  const submit = form?.querySelector('button#dl');
  if (!schoolAddress(location.href) || !form || form.method !== 'post' || !schoolAddress(form.action) ||
      !['', '_self'].includes(form.target) || submit?.matches('[formaction],[formmethod],[formtarget]') ||
      ![user, password, submit].every(field => field?.form === form && field.checkVisibility() && !field.disabled)) return null;
  if (needsVerification()) return null;
  return { user, password, submit };
}

async function signIn() {
  const fields = loginFields();
  const answer = await chrome.runtime.sendMessage({ type: 'school', ready: !!fields, verification: needsVerification() });
  if (!answer?.account || !fields) return;
  const current = loginFields();
  if (!current || current.user !== fields.user || current.password !== fields.password ||
      current.submit !== fields.submit || (fields.user.value && fields.user.value !== answer.account))
    return chrome.runtime.sendMessage({ type: 'school-interrupted', verification: needsVerification() });
  for (const [field, value] of [[fields.user, answer.account], [fields.password, answer.password]]) {
    field.value = value;
    field.dispatchEvent(new Event('input', { bubbles: true }));
    field.dispatchEvent(new Event('change', { bubbles: true }));
  }
  if (loginFields()?.submit !== fields.submit) {
    fields.password.value = '';
    return chrome.runtime.sendMessage({ type: 'school-interrupted', verification: needsVerification() });
  }
  fields.submit.click();
}

chrome.runtime.onMessage.addListener(request => {
  if (request.type === 'user-sign-in') signIn();
});
// The university attaches its sign-in handler to a button after the page loads.
if (document.readyState === 'complete') setTimeout(signIn, 0);
else window.addEventListener('load', () => setTimeout(signIn, 0), { once: true });
