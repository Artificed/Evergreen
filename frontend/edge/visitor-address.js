function handler(event) {
  const request = event.request;
  request.headers["x-visitor-address"] = { value: event.viewer.ip };
  return request;
}
