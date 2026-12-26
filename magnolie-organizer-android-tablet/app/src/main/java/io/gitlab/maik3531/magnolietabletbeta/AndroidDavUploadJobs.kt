package io.gitlab.maik3531.magnolietabletbeta

import android.app.job.JobInfo
import android.app.job.JobParameters
import android.app.job.JobScheduler
import android.app.job.JobService
import android.content.ComponentName
import android.content.Context
import android.os.Handler
import android.os.Looper
import android.os.PersistableBundle
import android.util.Log
import java.io.IOException
import java.util.concurrent.CancellationException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.net.ssl.SSLHandshakeException
import javax.net.ssl.SSLPeerUnverifiedException

private const val GRANT_EXTRA = "upload_folder_grant"

internal enum class DavUploadJob(val id: Int, val direction: DavOriginalsDirection) {
    PHOTO(97301, DavOriginalsDirection.PHOTO_UPLOAD),
    VIDEO(97302, DavOriginalsDirection.VIDEO_UPLOAD);

    fun wantedGrant(status: DavAccountStatus, hasPermission: (DavOriginalsDirection, DavOriginalsFolderGrant) -> Boolean): String? {
        val account = status.configuration?.takeIf { it.davEnabled && status.credentialPresent == true } ?: return null
        val grant = account.originals[direction] ?: return null
        return grant.id.takeIf { hasPermission(direction, grant) }
    }

    companion object {
        private val grantId = Regex("[0-9a-f]{32}")

        fun forGrant(id: Int, grant: String?): DavUploadJob? =
            entries.firstOrNull { it.id == id && grant != null && grantId.matches(grant) }
    }
}

internal object AndroidDavUploadJobs {
    fun isScheduled(context: Context, direction: DavOriginalsDirection, grant: DavOriginalsFolderGrant): Boolean {
        val slot = DavUploadJob.entries.firstOrNull { it.direction == direction } ?: return false
        val expectedService = ComponentName(context, AndroidDavUploadJobService::class.java)
        val job = try { context.getSystemService(JobScheduler::class.java)?.getPendingJob(slot.id) } catch (_: RuntimeException) {
            null
        } ?: return false
        return job.service == expectedService && job.extras.getString(GRANT_EXTRA) == grant.id
    }

    fun restore(context: Context) {
        val status = try { AndroidDavAccounts.service(context).status() } catch (_: Exception) {
            Log.w("MagnolieDavUpload", "Could not read the saved upload selections")
            return
        }
        reconcile(context, status)
    }

    /** Called on the serial account/storage executor after a saved change or app start. */
    fun reconcile(context: Context, status: DavAccountStatus) {
        val scheduler = context.getSystemService(JobScheduler::class.java) ?: return
        val service = ComponentName(context, AndroidDavUploadJobService::class.java)
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        for (slot in DavUploadJob.entries) try {
            val wanted = slot.wantedGrant(status, trees::hasPermission)
            val runningOrPending = scheduler.getPendingJob(slot.id)
            if (runningOrPending != null && runningOrPending.service != service) continue
            if (wanted == null) {
                if (runningOrPending != null) scheduler.cancel(slot.id)
            } else if (runningOrPending?.extras?.getString(GRANT_EXTRA) != wanted) {
                val extras = PersistableBundle().apply { putString(GRANT_EXTRA, wanted) }
                val job = JobInfo.Builder(slot.id, service).setExtras(extras)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPersisted(true)
                    .setPeriodic(TimeUnit.MINUTES.toMillis(15))
                    .build()
                if (scheduler.schedule(job) != JobScheduler.RESULT_SUCCESS) logScheduleFailure(slot)
            }
        } catch (_: RuntimeException) {
            logScheduleFailure(slot)
        }
    }

    private fun logScheduleFailure(slot: DavUploadJob) {
        Log.w("MagnolieDavUpload", "Could not reconcile ${slot.direction.wireName}")
    }
}

/** The platform owns connectivity and retry timing; the native pass owns all file authority. */
class AndroidDavUploadJobService : JobService() {
    private class Run(val grantId: String, val cancellation: DavCancellation)
    private val worker = Executors.newSingleThreadExecutor()
    private val main = Handler(Looper.getMainLooper())
    private val active = mutableMapOf<Int, Run>()

    override fun onStartJob(params: JobParameters): Boolean {
        val grant = params.extras.getString(GRANT_EXTRA) ?: return false
        val slot = DavUploadJob.forGrant(params.jobId, grant) ?: return false
        if (params.jobId in active) return false
        val run = Run(grant, DavCancellation())
        active[params.jobId] = run
        worker.execute {
            val retry = try {
                AndroidDavUploadPreparation.runOnce(applicationContext, slot.direction, grant, run.cancellation)
                AndroidDavUploadPreparation.runDeletionOnce(applicationContext, slot.direction, grant, run.cancellation)
                false
            } catch (_: CancellationException) {
                false
            } catch (error: Exception) {
                retryDavUploadJob(error)
            }
            main.post {
                if (active[params.jobId] === run) {
                    active.remove(params.jobId)
                    jobFinished(params, retry)
                }
            }
        }
        return true
    }

    override fun onStopJob(params: JobParameters): Boolean {
        val run = active[params.jobId]?.takeIf { it.grantId == params.extras.getString(GRANT_EXTRA) } ?: return false
        active.remove(params.jobId)
        run.cancellation.cancel()
        return true
    }

    override fun onDestroy() {
        active.values.forEach { it.cancellation.cancel() }
        active.clear()
        worker.shutdownNow()
        super.onDestroy()
    }
}

internal fun retryDavUploadJob(error: Exception): Boolean {
    if (error is SSLHandshakeException || error is SSLPeerUnverifiedException) return false
    if (error is IOException) return true
    if (error !is DavException) return false
    return error.code in setOf("timeout", "incomplete_response", "transport_error") ||
        error.status in setOf(408, 429) || error.status?.let { it in 500..599 } == true
}
