function handler(event) {
  const response = event.response;
  for (const name in headers) {
    response.headers[name.toLowerCase()] = { value: headers[name] };
  }
  return response;
}
