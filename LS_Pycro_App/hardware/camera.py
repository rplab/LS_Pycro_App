import logging
import time
from abc import ABC, abstractmethod

from LS_Pycro_App.hardware.exceptions_handle import handle_exception
from LS_Pycro_App.utils.abc_attributes_wrapper import abstractattributes
from LS_Pycro_App.utils import general_functions, constants, exceptions
from LS_Pycro_App.utils.pycro import studio, core


#Micro-Manager "Multi Camera" utility device. On Klamath it combines HamamatsuHam_DCAM and
#HamamatsuHam_DCAM2 for simultaneous dual-camera acquisition (see KLA_23April2026_CLS3.cfg).
MULTI_CAM_NAME = "MultiCamera"


def _get_default_camera_name() -> str:
    """
    Returns the label of the camera Micro-Manager is configured to use (Core-Camera).

    If the app previously exited in the middle of a dual-camera acquisition, Core-Camera may still be
    the MultiCamera device; in that case the first physical camera is returned.
    """
    name = core.get_camera_device()
    if name == MULTI_CAM_NAME:
        name = core.get_property(MULTI_CAM_NAME, "Physical Camera 1")
    return name


def select_multi_camera():
    """
    Makes the MultiCamera device Micro-Manager's active camera (dual-camera acquisitions, Klamath only).
    Must not be called while a sequence acquisition (including live mode) is running.
    """
    if core.get_camera_device() != MULTI_CAM_NAME:
        core.set_camera_device(MULTI_CAM_NAME)


@abstractattributes
class Camera(ABC):
    #"abstract attributes" Interpreter will throw an error if the following aren't declared.
    MAX_EXPOSURE : float
    MIN_EXPOSURE : float

    @abstractmethod
    def set_burst_mode(cls):
        """
        puts camera into burst (continuous) mode, using internal trigger to
        take images.
        """
        pass
    
    _logger = logging.getLogger(__name__)
    CAM_NAME : str = _get_default_camera_name()

    _WAIT_FOR_IMAGE_MS : float = 0.01
    #A snap gives up if no frame arrives within (exposure + this margin).
    SNAP_TIMEOUT_MARGIN_S : float = 2.0
    DEFAULT_EXPOSURE : float = 20
    #Exposure-setting safeguard (see _apply_exposure()). Values in ms.
    #Requested and camera-reported exposures closer than this are treated as "the same value".
    _SAME_EXPOSURE_TOLERANCE_MS : float = 0.5
    #Size of the temporary change used to avoid sending the camera its current exposure.
    _EXPOSURE_NUDGE_MS : float = 1.0

    @classmethod
    def select(cls):
        """
        Makes this camera Micro-Manager's active (Core-Camera) device, if it isn't already.

        MMCore refuses to change the camera while a sequence acquisition (which includes live mode) is
        running, even if the requested camera is the current one, so set_camera_device() is only called
        when the camera actually needs to change. Callers must make sure no sequence acquisition is running.
        """
        if core.get_camera_device() != cls.CAM_NAME:
            core.set_camera_device(cls.CAM_NAME)
            cls._logger.info(f"Active camera set to {cls.CAM_NAME}")
    
    @classmethod
    @handle_exception
    def set_property(cls, property_name: str, value):
        """
        Sets given camera MM property to value.
        """
        core.set_property(cls.CAM_NAME, property_name, value)

    @classmethod
    @handle_exception
    def set_exposure(cls, exposure: float):
        #Sets the exposure of this specific camera (by label), without changing the active camera.
        cls._apply_exposure(exposure)
        cls._logger.info(f"{cls.CAM_NAME} exposure set to {exposure} ms")

    @classmethod
    def _apply_exposure(cls, exposure: float):
        """
        Sets this camera's exposure (ms), working around a fault seen on Klamath in Oct 2026 (Micro-Manager
        2.0.3 HamamatsuHam adapter with DCAM-API 18.5): sending the camera the exposure it already has stalls
        for ~5 s and leaves the camera at its 10 s maximum exposure, while its "Exposure" property still shows
        the requested value. See UNIFIED_CODEBASE_NOTES.md.

        1. If the camera's Exposure property already equals the request, first set a slightly different value,
           so the camera is never sent its current exposure.
        2. After setting, Micro-Manager's exposure for this camera (which reflected the real exposure in those
           tests) is checked. If it doesn't match, CameraExposureException is raised; set_exposure() and
           set_lsrm_mode() are wrapped by handle_exception, so the whole operation is retried once, recorded in
           the acquisition record, and fails (HardwareException) if it still doesn't match.
        """
        current = cls._get_exposure_property()
        if current is not None and abs(current - exposure) < cls._SAME_EXPOSURE_TOLERANCE_MS:
            nudge = cls._EXPOSURE_NUDGE_MS if exposure + cls._EXPOSURE_NUDGE_MS <= cls.MAX_EXPOSURE \
                else -cls._EXPOSURE_NUDGE_MS
            core.set_exposure(cls.CAM_NAME, exposure + nudge)
        core.set_exposure(cls.CAM_NAME, exposure)
        actual = cls._get_core_exposure()
        #The camera quantizes exposures (e.g. 10 -> 10.104 ms), so allow 10% + 1 ms.
        if actual is not None and abs(actual - exposure) > 0.1*exposure + 1.0:
            raise exceptions.CameraExposureException(
                f"{cls.CAM_NAME}: requested exposure {exposure} ms, but camera reports {actual} ms")

    @classmethod
    def _get_exposure_property(cls):
        """
        The camera's "Exposure" property (ms), or None if it can't be read. On Klamath this reflects the most
        recently requested exposure, not necessarily the real one.
        """
        try:
            return float(core.get_property(cls.CAM_NAME, "Exposure"))
        except Exception:
            return None

    @classmethod
    def _get_core_exposure(cls):
        """
        Micro-Manager's exposure (ms) for this camera, or None if it can't be read (verification is then
        skipped, with a warning).
        """
        try:
            return core.get_exposure(cls.CAM_NAME)
        except Exception:
            try:
                if core.get_camera_device() == cls.CAM_NAME:
                    return core.get_exposure()
            except Exception:
                pass
        cls._logger.warning(f"Could not read back {cls.CAM_NAME} exposure; exposure not verified")
        return None
        
    @classmethod
    @handle_exception
    def wait_for_camera(cls):
        core.wait_for_device(cls.CAM_NAME)
        cls._logger.info(f"Waiting for camera")

    @classmethod
    @handle_exception
    def start_sequence_acquisition(cls, num_frames: int):
        """
        Starts continuous sequence acquisition of number of images specified by num_frames.
        """
        cls.select()
        #start_sequence_acquisition takes the arguments (long numImages, double intervalMs, bool stopOnOverflow)
        core.start_sequence_acquisition(num_frames, 0, True)
        cls._logger.info(f"Started sequence acquistiion of {num_frames} frames")
    
    @classmethod
    @handle_exception
    def snap_image(cls):
        """
        Snaps an image with the camera. Image is then put in circular buffer where it can be grabbed with
        utils.pycro.pop_next_image(), which will return the image as a Micro-Manager image object.
        """
        core.stop_sequence_acquisition()
        cls.select()
        exposure_ms = core.get_exposure()
        #Originally when I scripted with MM, I would just use the snap() method in the studio.acquisition class, 
        # but this doesn't work with lsrm for some reason.
        core.start_sequence_acquisition(1, 0, True)
        #Waits until image is actually in buffer, but not forever: if no frame arrives within
        #exposure + SNAP_TIMEOUT_MARGIN_S (e.g. an external trigger never arrives), the snap fails loudly
        #instead of hanging the acquisition indefinitely.
        deadline = time.monotonic() + exposure_ms*constants.MS_TO_S + cls.SNAP_TIMEOUT_MARGIN_S
        while not core.get_remaining_image_count() > 0:
            if time.monotonic() > deadline:
                core.stop_sequence_acquisition()
                raise exceptions.CameraTimeoutException(
                    f"Snap timed out: {cls.CAM_NAME} received no frame within "
                    f"{exposure_ms} ms exposure + {cls.SNAP_TIMEOUT_MARGIN_S} s")
            core.sleep(cls._WAIT_FOR_IMAGE_MS)
        core.stop_sequence_acquisition()
        cls._logger.info(f"Snapped image")

    @classmethod
    @handle_exception
    def stop_live_acquisition(cls):
        """
        Turns live mode off in Micro-Manager, stopping live acquisition.
        """
        core.wait_for_device(cls.CAM_NAME)
        studio.live().set_live_mode_on(False)
        cls._logger.info(f"Stopped live acquisition")

    @classmethod
    @handle_exception
    def start_live_acquisition(cls):
        """
        Turns live mode on in Micro-Manager with this camera. Safe to call when live mode is already on.
        """
        live = studio.live()
        if live.is_live_mode_on():
            if core.get_camera_device() == cls.CAM_NAME:
                cls._logger.info(f"Live mode already on")
                return
            #Live is running on a different camera (e.g. MultiCamera); stop it so the camera can be changed.
            live.set_live_mode_on(False)
        if core.is_sequence_running():
            core.stop_sequence_acquisition()
        cls.select()
        core.wait_for_device(cls.CAM_NAME)
        live.set_live_mode_on(True)
        cls._logger.info(f"Started live acquisition")
        

class Pco(Camera):
    #Can't seem to figure out what the max or min is for PCO. Isn't clear in documentation.
    MAX_EXPOSURE = 2000
    MIN_EXPOSURE = .010

    #Camera property names
    _TRIGGER_MODE_PROP = "Triggermode"
    _ACQUIRE_MODE_PROP = "Acquiremode"

    #Camera properties
    _BURST_ACQUIRE_MODE = "Internal"
    _BURST_TRIGGER_MODE = "Software"
    _Z_STACK_ACQUIRE_MODE = "External"
    _Z_STACK_TRIGGER_MODE = "External"

    @classmethod
    @handle_exception
    def set_burst_mode(cls):
        cls.wait_for_camera()
        core.stop_sequence_acquisition()
        studio.live().set_live_mode_on(False)
        cls.set_property(cls._TRIGGER_MODE_PROP, cls._BURST_TRIGGER_MODE)
        cls.set_property(cls._ACQUIRE_MODE_PROP,cls. _BURST_ACQUIRE_MODE)

    @classmethod
    @handle_exception
    def set_ext_trig_mode(cls):
        """
        Sets the camera properties for a z-stack.

        Currently, only changes the trigger mode to external and changes
        the exposure time according to the parameters z_scan+_speed and exposure.

        Parameters:

        exposure:int - Sets the exposure time for scan, unless larger than
        max exposure time

        z_stack_speed:float - Used in determining max exposure time for scan
        """
        cls.wait_for_camera()
        core.stop_sequence_acquisition()
        studio.live().set_live_mode_on(False)
        cls.set_property(cls._TRIGGER_MODE_PROP, cls._Z_STACK_TRIGGER_MODE)
        cls.set_property(cls._ACQUIRE_MODE_PROP, cls._Z_STACK_ACQUIRE_MODE)


class Hamamatsu(Camera):
    """
    This class contains methods to and properties to control our Hamamatsu ORCA-Flash4.0 cameras.

    Klamath: 2 x C13440-20C (ORCA-Flash4.0 V3), connected by CameraLink through an Active Silicon FireBird
    AS-FBD-2XCLD-2PE8 frame grabber (camera 2 is the Hamamatsu2 class). (This comment previously said
    C11440-22CU, the ORCA-Flash4.0 V2, whose manual the old link below pointed to.)
    Willamette: Hamamatsu ORCA (replaced the broken PCO in 2026; model not recorded here).

    ORCA-Flash4.0 V3 manual (PDF):
    https://www.hamamatsu.com/content/dam/hamamatsu-photonics/sites/static/sys/en/manual/C13440-20CU_IM_En.pdf
    """
    MAX_EXPOSURE = 2000
    MIN_EXPOSURE = .010
    DEFAULT_BINNING = 1
    DETECTION_BINNING = 2
    DETECTION_EXPOSURE = 10

    #Hamamatsu property names
    _SENSOR_MODE_PROP = "SENSOR MODE"
    _TRIGGER_POLARITY_PROP = "TriggerPolarity"
    _TRIGGER_SOURCE_PROP = "TRIGGER SOURCE"
    _TRIGGER_ACTIVE_PROP = "TRIGGER ACTIVE"
    _ILI_PROP = "INTERNAL LINE INTERVAL"
    _READOUT_DIRECTION_PROP = "READOUT DIRECTION"

    #Hamamatsu properties
    _AREA_SENSOR_MODE = "AREA"
    _LSRM_SENSOR_MODE = "PROGRESSIVE"
    _NEGATIVE_POLARITY = "NEGATIVE"
    _POSITIVE_POLARITY= "POSITIVE"
    _INTERNAL_SOURCE = "INTERNAL"
    _EXTERNAL_SOURCE = "EXTERNAL"
    _EDGE_TRIGGER = "EDGE"
    _SYNC_READOUT = "SYNCREADOUT"
    READOUT_PER_ROW_S = 9.74436*10**-6
    NUM_LINES_DELAY = 9
    #Must not exceed GalvoSettings.FRAMERATE_TOP_LIMIT (40); it was 49, which the galvo settings silently capped
    #at 40 while the PLC still pulsed at the requested rate.
    LSRM_MAX_FRAMERATE = 40
    #Readout direction for lightsheet readout mode, e.g. "FORWARD" or "BACKWARD" (check the values offered in
    #Micro-Manager's Device Property Browser). It must match the galvo sweep, which runs from lsrm_lower (top of
    #the image) to lsrm_upper (bottom). None: leave the camera's setting unchanged (it is logged on entering
    #LSRM). When set, the previous (area-mode) direction is restored when the camera leaves LSRM.
    LSRM_READOUT_DIRECTION = None
    #area-mode readout direction saved per camera while in LSRM (see _set_lsrm_readout_direction())
    _saved_readout_direction = {}

    @classmethod
    @handle_exception
    def set_burst_mode(cls):
        cls.stop_live_acquisition()
        cls.set_property(cls._SENSOR_MODE_PROP, cls._AREA_SENSOR_MODE)
        cls._restore_readout_direction()
        cls.set_property(cls._TRIGGER_POLARITY_PROP, cls._NEGATIVE_POLARITY)
        cls.set_property(cls._TRIGGER_SOURCE_PROP, cls._INTERNAL_SOURCE)
        cls.set_property(cls._TRIGGER_ACTIVE_PROP, cls._EDGE_TRIGGER)

    @classmethod
    @handle_exception
    def set_edge_trigger_mode(cls):
        """
        Puts camera into edge trigger mode. Exposure time is limited by framerate, and so exposure time passed in
        may not be the actual exposure time set. See the Hamamatsu documentation for more details.

        Currently used during z-stacks where the desired exposure time is below 1/stage_speed. 
        """
        cls.stop_live_acquisition()
        cls.set_property(cls._SENSOR_MODE_PROP, cls._AREA_SENSOR_MODE)
        cls._restore_readout_direction()
        cls.set_property(cls._TRIGGER_POLARITY_PROP, cls._POSITIVE_POLARITY)
        cls.set_property(cls._TRIGGER_SOURCE_PROP, cls._EXTERNAL_SOURCE)
        cls.set_property(cls._TRIGGER_ACTIVE_PROP, cls._EDGE_TRIGGER)

    @classmethod
    @handle_exception
    def set_sync_readout_mode(cls):
        """
        Puts camera into edge trigger mode. Default camera mode for a z-stack in normal galvo scanning mode
        (dslm() in galvo commands).

        """
        cls.stop_live_acquisition()
        cls.set_property(cls._SENSOR_MODE_PROP,cls._AREA_SENSOR_MODE)
        cls._restore_readout_direction()
        cls.set_property(cls._TRIGGER_POLARITY_PROP, cls._POSITIVE_POLARITY)
        cls.set_property(cls._TRIGGER_SOURCE_PROP, cls._EXTERNAL_SOURCE)
        cls.set_property(cls._TRIGGER_ACTIVE_PROP, cls._SYNC_READOUT)
        
    @classmethod
    @handle_exception
    def set_lsrm_mode(cls, ili: float, num_lines: int):
        """
        Sets camera to lsrm mode with given internal line interval (ili) and 
        number of lines (num_lines) which are used to calculate exposure time.
        In this mode, the camera is synced to the laser position to exclude
        light from objects not directly in the laser's path. Please read our 
        lab's lightsheet readout mode guide or the Hamamatsu documentation
        for a full explanation.

        parameters:

        ili : float 
        Internal Line Interval. Sets the readout sweeping frequency of lsrm.

        num_lines : int
        sets the number of lines that are active at one time. Essentially sets the exposure
        of each line equal to num_lines.
        """
        cls.stop_live_acquisition()
        line_interval = ili*constants.S_TO_MS
        cls.set_property(cls._SENSOR_MODE_PROP, cls._LSRM_SENSOR_MODE)
        cls._set_lsrm_readout_direction()
        cls.set_property(cls._TRIGGER_POLARITY_PROP, cls._POSITIVE_POLARITY)
        cls.set_property(cls._TRIGGER_SOURCE_PROP, cls._EXTERNAL_SOURCE)
        cls.set_property(cls._TRIGGER_ACTIVE_PROP, cls._EDGE_TRIGGER)
        cls.set_property(cls._ILI_PROP, line_interval)
        cls._apply_exposure(line_interval * int(num_lines))
        cls._log_lsrm_state(line_interval, int(num_lines))

    @classmethod
    def _set_lsrm_readout_direction(cls):
        """
        If LSRM_READOUT_DIRECTION is set, sets the camera's readout direction for lightsheet readout mode, saving
        the previous (area-mode) value for _restore_readout_direction(). Failures are logged, not raised.
        """
        if cls.LSRM_READOUT_DIRECTION is None:
            return
        try:
            current = core.get_property(cls.CAM_NAME, cls._READOUT_DIRECTION_PROP)
            if current != cls.LSRM_READOUT_DIRECTION:
                cls._saved_readout_direction.setdefault(cls.CAM_NAME, current)
                core.set_property(cls.CAM_NAME, cls._READOUT_DIRECTION_PROP, cls.LSRM_READOUT_DIRECTION)
        except Exception as e:
            cls._logger.warning(f"{cls.CAM_NAME}: could not set {cls._READOUT_DIRECTION_PROP} to "
                                f"{cls.LSRM_READOUT_DIRECTION} ({e!r})")

    @classmethod
    def _restore_readout_direction(cls):
        """Restores the readout direction saved on entering LSRM, if any. Failures are logged, not raised."""
        previous = cls._saved_readout_direction.pop(cls.CAM_NAME, None)
        if previous is None:
            return
        try:
            core.set_property(cls.CAM_NAME, cls._READOUT_DIRECTION_PROP, previous)
        except Exception as e:
            cls._logger.warning(f"{cls.CAM_NAME}: could not restore {cls._READOUT_DIRECTION_PROP} to {previous} ({e!r})")

    @classmethod
    def _log_lsrm_state(cls, line_interval_ms: float, num_lines: int):
        """
        Logs the readout direction and the line interval the camera reports. The galvo assumes the requested line
        interval; if the camera rounded it, the beam drifts relative to the exposing rows over a frame.
        """
        try:
            direction = core.get_property(cls.CAM_NAME, cls._READOUT_DIRECTION_PROP)
        except Exception:
            direction = "unknown"
        try:
            reported = float(core.get_property(cls.CAM_NAME, cls._ILI_PROP))
        except Exception:
            reported = None
        message = (f"{cls.CAM_NAME} lightsheet readout: direction {direction}; line interval requested "
                   f"{line_interval_ms*1000:.3f} us")
        if reported is None:
            cls._logger.info(message)
            return
        message += f", camera reports {reported*1000:.3f} us"
        #The property is shown to 0.0001 ms (0.1 us), so differences up to 0.05 us are display rounding. A real
        #difference shifts the beam relative to the exposing rows by drift_rows over a frame.
        drift_rows = (reported - line_interval_ms)/line_interval_ms*2048
        if abs(reported - line_interval_ms) <= 0.00006:
            cls._logger.info(message + " (equal within the precision shown)")
            return
        message += f" ({drift_rows:+.1f} rows of drift over a frame)"
        if abs(drift_rows) > num_lines/2:
            cls._logger.warning(message + ": more than half the band of exposing rows")
        else:
            cls._logger.info(message)

    #helpers
    @classmethod
    @handle_exception
    def get_edge_trigger_exposure(cls, desired_exposure, framerate):
        """
        Takes desired exposure time and returns it if it's appropriate for edge trigger mode. If it's outside of the range
        of appropriate exposure times, returns closest limiting exposure. 
        
        The Hamamatsu documentation says that the maximum framerate is given by 1/(Vn/2*1H + Exp + 1H * 10) where Vn is the 
        number of lines (pixel rows), Exp is the exposure, and 1H is the readout of a single pixel row. From this, we can 
        solve for the exposure, which gives us max_exp = 1/framerate - readout_delay where readout_delay is the additional
        readout of pixel rows.
        
        Please see the framerate section of the Hamamatsu documentation for more details on this.
        """
        if not core.is_sequence_running():
            readout_delay = cls.get_edge_trigger_readout(core.get_image_height())
            max_exposure = (1/framerate - readout_delay)*constants.S_TO_MS
            exposure = general_functions.value_in_range(desired_exposure, cls.MIN_EXPOSURE, max_exposure)
        else:
            exposure = desired_exposure
        return exposure
    
    @classmethod
    @handle_exception
    def get_max_edge_trigger_exposure(cls, framerate):
        """
        Takes desired exposure time and returns it if it's appropriate for edge trigger mode. If it's outside of the range
        of appropriate exposure times, returns closest limiting exposure. 
        
        The Hamamatsu documentation says that the maximum framerate is given by 1/(Vn/2*1H + Exp + 1H * 10) where Vn is the 
        number of lines (pixel rows), Exp is the exposure, and 1H is the readout of a single pixel row. From this, we can 
        solver for the exposure, which gives us max_exp = 1/framerate - readout_delay where readout_delay is the additional
        readout of pixel rows.
        
        Please see the framerate section of the Hamamatsu documentation for more details on this.
        """
        readout_delay = cls.get_edge_trigger_readout(core.get_image_height())
        return (1/framerate - readout_delay)*constants.S_TO_MS

    @classmethod
    @handle_exception
    def get_edge_trigger_readout(cls, image_height):
        """
        This is the readout time plus delay from the framerate calculation in the Hamamatsu documentation.
        Symbolocally, this is 1H*(Vn/2 + 10) where1 H is the readout of one single row and Vn is the number of pixel rows.
        """
        return cls.READOUT_PER_ROW_S*(image_height/2 + cls.NUM_LINES_DELAY)
    
    @classmethod
    @handle_exception
    def set_binning(cls, binning: int):
        """
        Sets binning to given binning, Binning should be an integer: 1 for no binning, 2 for 2x2 binning
        or 4 for 4x4 binning.
        """
        cls.set_property("Binning", f"{binning}x{binning}")
        cls.wait_for_camera()


class Hamamatsu2(Hamamatsu):
    """
    Second Hamamatsu camera on Klamath, used only for dual-camera acquisitions (channels named in
    acquisition.imaging.DUAL_CAMERA_CHANNELS). Its device label is fixed because it is never the
    Micro-Manager Core-Camera at startup.
    """
    CAM_NAME = "HamamatsuHam_DCAM2"
