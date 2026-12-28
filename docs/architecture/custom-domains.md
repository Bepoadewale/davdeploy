# Custom domains

A service can be served at the customer's own hostname, such as `app.example.com`. Four blueprints offer it, and
each serves the hostname through a CloudFront distribution:

| Blueprint | Distribution |
| --- | --- |
| Static website | Always has one, in front of its private bucket |
| Virtual machine and Kubernetes | Always have one, in front of the instance or the load balancer |
| Container service (web, with its database or cache) | Has one only with a hostname, in front of the service's own ECS Express endpoint |

Serverless APIs have no custom domain yet.

## How a hostname is attached

1. **Request.** The customer sets the hostname (`revise-requirements --custom-domain`). The next deploy requests a
   public ACM certificate for exactly that name, validated through DNS. CloudFront takes certificates only from
   us-east-1, so outside us-east-1 the plan requests it through a second, aliased us-east-1 provider.
2. **Validate.** DavDeploy shows the validation record (`custom-domain`). The customer adds it at their DNS provider.
3. **Attach.** Once the record resolves in public DNS, the next plan waits for ACM to issue the certificate. Then it
   gives the distribution the hostname as its one alias, with that certificate (SNI, TLS 1.2 or later).
4. **Point.** The customer points the hostname at the distribution with a CNAME, or their DNS provider's ALIAS.

## A container service's distribution

The distribution sends every request, uncached, to the service's endpoint over HTTPS. It passes every viewer header
except `Host`, so the endpoint receives its own hostname, which is what ECS Express routes by.

The origin is a typed reference to the plan's own service. The compiler renders an `https_host` reference as
`trimprefix(<endpoint>, "https://")`, the one function it emits, and the plan policy requires exactly that expression.

A hostname is not offered with user sign-in or background jobs: with either, the deploy session would exceed the
2,048-byte STS limit. With the web service, its database, its cache, or both, the session fits in every supported
region (at most 2,018 bytes).

## Isolation

| Layer | What it allows |
| --- | --- |
| Deploy session | `cloudfront:CreateDistribution` and `acm:RequestCertificate` only with the tenant's tag value; distribution and certificate actions only while they carry it |
| Deploy role ceiling | Unchanged: the container managed policy already allows CloudFront and the certificate actions, with a tenant tag |
| Plan session | Reads of the account's distributions and of us-east-1 certificates |
| Plan policy | The certificate for exactly the approved hostname; the alias only once attached; the distribution's exact shape and origin |
| Teardown | The distribution (by its tag and its comment, which names the tenant) and the certificate, each confirmed deleted |
