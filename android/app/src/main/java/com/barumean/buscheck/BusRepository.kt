package com.barumean.buscheck

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import org.json.JSONArray
import org.json.JSONObject
import java.net.HttpURLConnection
import java.net.URL
import java.net.URLEncoder
import kotlin.math.ceil

/**
 * 경기도 버스정보시스템(GBIS) API v2 로 도착정보를 조회한다.
 * 파이썬 스크립트(scripts/check_bus_arrival.py)의 조회/파싱 로직을 그대로 옮긴 것.
 */
object BusRepository {
    private const val ARRIVAL_URL =
        "https://apis.data.go.kr/6410000/busarrivalservice/v2/getBusArrivalListv2"

    /** 특정 정류소에서 특정 노선의 도착예정 문구를 돌려준다. */
    suspend fun getArrival(serviceKey: String, stationId: String, routeName: String): String =
        withContext(Dispatchers.IO) {
            try {
                val json = fetch(serviceKey, stationId) ?: return@withContext "조회 실패"
                parseArrival(json, routeName)
            } catch (e: Exception) {
                "조회 실패 (${e.message ?: e.javaClass.simpleName})"
            }
        }

    private fun fetch(serviceKey: String, stationId: String): JSONObject? {
        val key = URLEncoder.encode(serviceKey, "UTF-8")
        val urlStr = "$ARRIVAL_URL?serviceKey=$key&stationId=$stationId&format=json"
        val conn = (URL(urlStr).openConnection() as HttpURLConnection).apply {
            requestMethod = "GET"
            connectTimeout = 10_000
            readTimeout = 10_000
        }
        try {
            val code = conn.responseCode
            if (code !in 200..299) throw RuntimeException("HTTP $code")
            val text = conn.inputStream?.bufferedReader()?.use { it.readText() }?.trim() ?: return null
            // 인증키 오류 등에서는 JSON 대신 XML 오류 문서가 오기도 한다.
            if (text.startsWith("<")) {
                throw RuntimeException("인증키/요청 오류(비정상 응답)")
            }
            return JSONObject(text)
        } finally {
            conn.disconnect()
        }
    }

    /** 응답이 최상위 또는 response 키 아래에 올 수 있어 실제 계층을 찾는다. */
    private fun unwrap(data: JSONObject): JSONObject {
        if (data.has("msgHeader") || data.has("msgBody")) return data
        for (key in listOf("response", "Response", "OpenAPI_ServiceResponse")) {
            data.optJSONObject(key)?.let { return it }
        }
        return data
    }

    /** msgBody 아래의 리스트(항목이 하나면 객체로 오기도 함)를 항상 List 로 만든다. */
    private fun extractList(msgBody: JSONObject?, vararg keys: String): List<JSONObject> {
        if (msgBody == null) return emptyList()
        for (key in keys) {
            when (val v = msgBody.opt(key)) {
                is JSONArray -> return (0 until v.length()).mapNotNull { v.optJSONObject(it) }
                is JSONObject -> return listOf(v)
            }
        }
        return emptyList()
    }

    private fun parseArrival(data: JSONObject, routeName: String): String {
        val body = unwrap(data)
        val header = body.optJSONObject("msgHeader")
        val resultCode = header?.opt("resultCode")?.toString()
        // 결과 없음: 지금 도착 예정인 버스가 없는 정상 응답
        if (resultCode == "4") return "도착 예정 버스 없음"
        if (resultCode != "0" && resultCode != "200") {
            val detail = header?.opt("resultMessage") ?: resultCode ?: "알 수 없는 응답"
            return "조회 실패 ($detail)"
        }
        val items = extractList(body.optJSONObject("msgBody"), "busArrivalList", "busArrivalItem")
        val matches = items.filter { it.optString("routeName").trim() == routeName.trim() }
        if (matches.isEmpty()) return "노선 정보 없음"
        val best = matches.minByOrNull { it.optInt("staOrder", 0) } ?: return "노선 정보 없음"
        return formatArrival(best)
    }

    /** nth번째 차량의 도착까지 남은 분. 초 단위 값이 없으면 분 단위 값을 쓴다. */
    private fun predictedMinutes(item: JSONObject, nth: Int): Int? {
        val seconds = item.optInt("predictTimeSec$nth", 0)
        if (seconds > 0) return ceil(seconds / 60.0).toInt()
        return item.optInt("predictTime$nth", 0).takeIf { it > 0 }
    }

    private fun formatArrival(item: JSONObject): String {
        // flag: RUN/PASS=운행중, STOP=운행종료, WAIT=회차지대기
        val flag = item.optString("flag").trim().uppercase()
        if (flag == "STOP") return "운행 종료"

        val first = predictedMinutes(item, 1)
            ?: return if (flag == "WAIT") "회차지 대기 중" else "도착 정보 없음"
        val notes = listOfNotNull(
            "회차지 대기 중".takeIf { flag == "WAIT" },
            predictedMinutes(item, 2)?.let { "다음 ${it}분" },
        )
        val text = "${first}분 후 도착예정"
        return if (notes.isEmpty()) text else "$text (${notes.joinToString(", ")})"
    }
}
