import { get, post } from "../api/client.js";

export function createLecture(topic, accessToken) {
  return post("/lectures", { body: { topic }, token: accessToken });
}

export function generateModules(lectureId, accessToken) {
  return post(`/lectures/${lectureId}/modules`, { token: accessToken });
}

export function createSession(lectureId, accessToken) {
  return post(`/lectures/${lectureId}/session`, { token: accessToken });
}

export function listLectures(accessToken) {
  return get("/lectures", { token: accessToken });
}

export function getLecture(lectureId, accessToken) {
  return get(`/lectures/${lectureId}`, { token: accessToken });
}
