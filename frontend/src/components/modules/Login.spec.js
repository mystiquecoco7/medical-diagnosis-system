import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, expect, it, vi } from 'vitest';
import { loginVerification, setCookie } from '@/api/api';
import Login from './Login.vue';

vi.mock('@/api/api', () => ({
  loginVerification: vi.fn(), setToken: vi.fn(), setCookie: vi.fn(), convertBlobToBase64: vi.fn(),
}));
vi.mock('@/utils/tools', () => ({ msgHandle: vi.fn(), successHandle: vi.fn() }));

let wrapper;
afterEach(() => {
  wrapper?.unmount();
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

function openLogin(width = 1100) {
  vi.stubGlobal('innerWidth', width);
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, blob: async () => new Blob() }));
  const router = { push: vi.fn(), replace: vi.fn() };
  wrapper = mount(Login, { global: {
    mocks: { $router: router, $route: { query: { username: '示例用户' } } },
    directives: { loading: () => {} }, stubs: { ElIcon: true },
  } });
  return router;
}

it.each([['doctor', 'PatientManagement'], ['patient', 'PatientChecks'], ['admin', 'AdminPanel']])(
  'shows the password on request and routes %s after login', async (role, destination) => {
    vi.useFakeTimers();
    loginVerification.mockResolvedValue({ data: { code: 0, data: { role, userId: 'test-id', accessToken: 'test' } } });
    const router = openLogin();
    await flushPromises();
    expect(wrapper.get('.login-show').classes()).toContain('show-log-panel');
    expect(wrapper.get('input[type=text]').element.value).toBe('示例用户');
    const field = wrapper.get('input[aria-label="密码"]');
    await field.setValue('example');
    expect(field.attributes('type')).toBe('password');
    await wrapper.get('button[aria-label="显示密码"]').trigger('click');
    expect(field.attributes('type')).toBe('text');
    await wrapper.get('button[aria-label="隐藏密码"]').trigger('click');
    expect(field.attributes('type')).toBe('password');
    await wrapper.get('.login-input-button').trigger('click');
    await flushPromises();
    vi.advanceTimersByTime(1000);
    expect(setCookie).toHaveBeenCalledWith('role', role);
    expect(router.push).toHaveBeenCalledWith({ name: destination });
  });

it('preserves the registered username on the mobile redirect', () => {
  const router = openLogin(390);
  expect(router.replace).toHaveBeenCalledWith({ name: 'LoginMobile', query: { username: '示例用户' } });
});
