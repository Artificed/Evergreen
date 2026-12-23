function handler(event) {
  const request = event.request;
  const name = request.uri.split("/").pop();
  if (!name.includes(".")) {
    request.uri = "/index.html";
  }
  return request;
}
