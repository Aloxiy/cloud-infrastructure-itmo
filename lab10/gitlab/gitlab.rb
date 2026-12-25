require 'fileutils'
FileUtils.mkdir_p('/etc/gitlab/trusted-certs', mode: 0755)
FileUtils.install('/lab.crt', '/etc/gitlab/trusted-certs/lab.crt', mode: 0644)

external_url 'https://gitlab.tm-lab.test'
nginx['listen_port'] = 80
nginx['listen_https'] = false
letsencrypt['enable'] = false

registry_external_url 'https://registry.tm-lab.test'
registry_nginx['listen_port'] = 5050
registry_nginx['listen_https'] = false

# Small, isolated lab. No GitLab integrated monitoring stack.
puma['worker_processes'] = 0
puma['min_threads'] = 2
puma['max_threads'] = 4
sidekiq['concurrency'] = 5
postgresql['shared_buffers'] = '128MB'
prometheus_monitoring['enable'] = false
gitlab_kas['enable'] = false
gitlab_rails['initial_root_password'] = ENV.fetch('GITLAB_ROOT_PASSWORD')
gitlab_rails['omniauth_enabled'] = true
gitlab_rails['omniauth_allow_single_sign_on'] = ['openid_connect']
gitlab_rails['omniauth_block_auto_created_users'] = false
gitlab_rails['omniauth_providers'] = [
  {
    name: 'openid_connect',
    label: 'Keycloak',
    args: {
      name: 'openid_connect',
      scope: %w[openid profile email],
      response_type: 'code',
      issuer: 'https://sso.tm-lab.test/realms/technomarket',
      discovery: true,
      client_auth_method: 'basic',
      uid_field: 'sub',
      pkce: true,
      client_options: {
        identifier: 'gitlab',
        secret: ENV.fetch('GITLAB_OIDC_SECRET'),
        redirect_uri: 'https://gitlab.tm-lab.test/users/auth/openid_connect/callback'
      }
    }
  }
]
